import io
import json
import os
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from google import genai
from google.genai import types
from pypdf import PdfReader
import streamlit as st
from docx import Document

# Project root directory where prompt.txt and .env live
BASE_DIR = Path(__file__).resolve().parent
PROMPT_PATH = BASE_DIR / "prompt.txt"
ENV_PATH = BASE_DIR / ".env"

# Load environment variables from .env without overriding existing OS env vars
load_dotenv(dotenv_path=ENV_PATH, override=False)

MODEL_NAME = "gemini-3.5-flash-lite"


def load_system_prompt(prompt_file: Path) -> str:
    """Read the agent instructions from prompt.txt."""
    if not prompt_file.exists():
        raise FileNotFoundError(f"Missing required prompt file: {prompt_file.name}")
    content = prompt_file.read_text(encoding="utf-8").strip()
    if not content:
        raise ValueError(f"{prompt_file.name} is empty.")
    return content


def extract_text_from_upload(uploaded_file: Any) -> str:
    """Extract plain text from an uploaded PDF, DOCX, or TXT file in memory."""
    file_name = uploaded_file.name.lower()
    raw_bytes = uploaded_file.getvalue()

    if not raw_bytes:
        raise ValueError("The uploaded file is empty.")

    if file_name.endswith(".txt"):
        return raw_bytes.decode("utf-8", errors="replace").strip()

    if file_name.endswith(".docx"):
        doc = Document(io.BytesIO(raw_bytes))
        paragraphs = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
        # Also read table cells so requirements inside tables are not missed
        for table in doc.tables:
            for row in table.rows:
                cells = [cell.text.strip() for cell in row.cells if cell.text.strip()]
                if cells:
                    paragraphs.append(" | ".join(cells))
        return "\n".join(paragraphs).strip()

    if file_name.endswith(".pdf"):
        reader = PdfReader(io.BytesIO(raw_bytes))
        pages_text = []
        for idx, page in enumerate(reader.pages, start=1):
            page_text = (page.extract_text() or "").strip()
            if page_text:
                pages_text.append(f"--- Page {idx} ---\n{page_text}")
        return "\n\n".join(pages_text).strip()

    raise ValueError("Unsupported file type. Please upload a PDF, DOCX, or TXT file.")


def get_response_schema() -> dict[str, Any]:
    """Define the JSON schema enforced on Gemini's structured output."""
    return {
        "type": "OBJECT",
        "properties": {
            "findings": {
                "type": "ARRAY",
                "items": {
                    "type": "OBJECT",
                    "properties": {
                        "requirement_id": {"type": "STRING"},
                        "original_requirement": {"type": "STRING"},
                        "issue_category": {"type": "STRING"},
                        "explanation": {"type": "STRING"},
                        "severity": {"type": "STRING"},
                        "suggested_correction": {"type": "STRING"},
                        "clarification_questions": {
                            "type": "ARRAY",
                            "items": {"type": "STRING"},
                        },
                        "confidence_level": {"type": "NUMBER"},
                    },
                    "required": [
                        "requirement_id",
                        "original_requirement",
                        "issue_category",
                        "explanation",
                        "severity",
                        "suggested_correction",
                        "clarification_questions",
                        "confidence_level",
                    ],
                },
            }
        },
        "required": ["findings"],
    }


def validate_analysis_payload(data: Any) -> list[dict[str, Any]]:
    """Validate and normalize the parsed JSON returned by the model."""
    if not isinstance(data, dict) or "findings" not in data:
        raise ValueError("Model response missing top-level 'findings' object.")

    findings = data["findings"]
    if not isinstance(findings, list):
        raise ValueError("'findings' must be a list of requirement items.")

    valid_severities = {"Low", "Medium", "High", "Critical"}
    normalized: list[dict[str, Any]] = []

    for index, item in enumerate(findings, start=1):
        if not isinstance(item, dict):
            continue

        req_id = str(item.get("requirement_id") or f"REQ-{index:03d}").strip()
        original_req = str(item.get("original_requirement") or "").strip()
        category = str(item.get("issue_category") or "Ambiguous").strip()
        explanation = str(item.get("explanation") or "").strip()

        raw_severity = str(item.get("severity") or "Medium").strip().capitalize()
        severity = raw_severity if raw_severity in valid_severities else "Medium"

        correction = str(item.get("suggested_correction") or "").strip()

        raw_questions = item.get("clarification_questions")
        if isinstance(raw_questions, list):
            questions = [str(q).strip() for q in raw_questions if str(q).strip()]
        elif isinstance(raw_questions, str) and raw_questions.strip():
            questions = [raw_questions.strip()]
        else:
            questions = []

        try:
            confidence = float(item.get("confidence_level", 0.8))
            confidence = max(0.0, min(1.0, confidence))
        except (TypeError, ValueError):
            confidence = 0.8

        if original_req or explanation or correction:
            normalized.append(
                {
                    "requirement_id": req_id,
                    "original_requirement": original_req,
                    "issue_category": category,
                    "explanation": explanation,
                    "severity": severity,
                    "suggested_correction": correction,
                    "clarification_questions": questions,
                    "confidence_level": round(confidence, 2),
                }
            )

    return normalized


def analyze_prd_with_gemini(prd_text: str, system_prompt: str) -> list[dict[str, Any]]:
    """Send PRD text and system instructions to Gemini and return validated findings."""
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key or api_key == "YOUR_API_KEY_HERE":
        raise RuntimeError(
            "GEMINI_API_KEY is not configured. Add your key to the .env file."
        )

    user_message = (
        "Analyze the following Product Requirements Document (PRD). "
        "Extract each requirement or requirement block and evaluate it according to your instructions.\n\n"
        f"{prd_text}"
    )

    with genai.Client(api_key=api_key) as client:
        response = client.models.generate_content(
            model=MODEL_NAME,
            contents=user_message,
            config=types.GenerateContentConfig(
                system_instruction=system_prompt,
                temperature=0.2,
                response_mime_type="application/json",
                response_schema=get_response_schema(),
            ),
        )

    response_text = (response.text or "").strip()
    if not response_text:
        raise ValueError("Received an empty response from Gemini.")

    try:
        parsed = json.loads(response_text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Failed to parse model output as JSON: {exc}") from exc

    return validate_analysis_payload(parsed)


def build_markdown_report(source_name: str, findings: list[dict[str, Any]]) -> str:
    """Build a readable Markdown report for download."""
    lines = [
        "# PRD Analyzer AI — Quality Review Report",
        f"**Source Document:** `{source_name}`",
        f"**Total Issues Identified:** {len(findings)}",
        "",
    ]

    for item in findings:
        lines.extend(
            [
                f"## {item['requirement_id']} — {item['issue_category']} (Severity: {item['severity']})",
                f"- **Confidence:** {int(item['confidence_level'] * 100)}%",
                f"- **Original Requirement:** {item['original_requirement']}",
                f"- **Explanation:** {item['explanation']}",
                f"- **Suggested Correction:** {item['suggested_correction']}",
            ]
        )
        if item["clarification_questions"]:
            lines.append("- **Clarification Questions:**")
            for q in item["clarification_questions"]:
                lines.append(f"  - {q}")
        else:
            lines.append("- **Clarification Questions:** None")
        lines.append("")

    return "\n".join(lines).strip()


def render_dashboard(findings: list[dict[str, Any]]) -> None:
    """Display summary metrics and issue category breakdown."""
    st.subheader("Analysis Summary")

    total_issues = len(findings)
    high_or_critical = sum(
        1 for f in findings if f["severity"] in {"High", "Critical"}
    )
    avg_confidence = (
        round(sum(f["confidence_level"] for f in findings) / total_issues * 100)
        if total_issues
        else 0
    )

    col1, col2, col3 = st.columns(3)
    col1.metric("Identified Issues", total_issues)
    col2.metric("High / Critical Severity", high_or_critical)
    col3.metric("Average Confidence", f"{avg_confidence}%")

    if not findings:
        st.info("No issues were returned for this document.")
        return

    # Count issues by category
    category_counts: dict[str, int] = {}
    severity_counts: dict[str, int] = {}
    for item in findings:
        cat = item["issue_category"]
        sev = item["severity"]
        category_counts[cat] = category_counts.get(cat, 0) + 1
        severity_counts[sev] = severity_counts.get(sev, 0) + 1

    left_col, right_col = st.columns(2)
    with left_col:
        st.markdown("**Issue Categories**")
        st.table(
            [{"Category": k, "Count": v} for k, v in sorted(category_counts.items())]
        )
    with right_col:
        st.markdown("**Severity Breakdown**")
        st.table(
            [{"Severity": k, "Count": v} for k, v in sorted(severity_counts.items())]
        )


def render_corrections(findings: list[dict[str, Any]]) -> None:
    """Display side-by-side original vs. corrected requirements and details."""
    st.subheader("Requirement Corrections & Details")

    categories = ["All"] + sorted({f["issue_category"] for f in findings})
    severities = ["All", "Critical", "High", "Medium", "Low"]

    filter_col1, filter_col2 = st.columns(2)
    selected_category = filter_col1.selectbox("Filter by Issue Category", categories)
    selected_severity = filter_col2.selectbox("Filter by Severity", severities)

    filtered = [
        f
        for f in findings
        if (selected_category == "All" or f["issue_category"] == selected_category)
        and (selected_severity == "All" or f["severity"] == selected_severity)
    ]

    if not filtered:
        st.warning("No findings match the selected filters.")
        return

    for item in filtered:
        header = (
            f"{item['requirement_id']} | {item['issue_category']} | "
            f"Severity: {item['severity']} | Confidence: {int(item['confidence_level'] * 100)}%"
        )
        with st.expander(header, expanded=True):
            orig_col, corr_col = st.columns(2)
            with orig_col:
                st.markdown("**Original Requirement**")
                st.write(item["original_requirement"])
            with corr_col:
                st.markdown("**Suggested Correction**")
                st.write(item["suggested_correction"])

            st.markdown("**Why This Is an Issue**")
            st.write(item["explanation"])

            if item["clarification_questions"]:
                st.markdown("**Clarification Questions**")
                for question in item["clarification_questions"]:
                    st.markdown(f"- {question}")


def main() -> None:
    st.set_page_config(page_title="PRD Analyzer AI", layout="wide")
    st.title("PRD Analyzer AI")
    st.caption(
        "Upload a Product Requirements Document (PDF, DOCX, or TXT) to detect ambiguities, "
        "gaps, contradictions, and untestable statements."
    )

    # Session state keeps analysis results across widget interactions
    if "analysis_results" not in st.session_state:
        st.session_state.analysis_results = None
    if "analyzed_filename" not in st.session_state:
        st.session_state.analyzed_filename = ""

    st.divider()
    st.subheader("1. Upload PRD")
    uploaded_file = st.file_uploader(
        "Choose a PRD file",
        type=["pdf", "docx", "txt"],
        help="Supported formats: PDF, DOCX, TXT",
    )

    analyze_clicked = st.button(
        "Analyze PRD",
        type="primary",
        disabled=uploaded_file is None,
    )

    if analyze_clicked and uploaded_file is not None:
        try:
            with st.spinner("Extracting document text and loading agent instructions..."):
                system_prompt = load_system_prompt(PROMPT_PATH)
                prd_text = extract_text_from_upload(uploaded_file)

            if len(prd_text) < 20:
                st.error(
                    "Extracted text is too short to analyze. Make sure the file contains readable requirements."
                )
                return

            with st.spinner("Analyzing requirements with Gemini..."):
                findings = analyze_prd_with_gemini(prd_text, system_prompt)

            st.session_state.analysis_results = findings
            st.session_state.analyzed_filename = uploaded_file.name
            st.success(f"Analysis complete for '{uploaded_file.name}'.")

        except FileNotFoundError as exc:
            st.error(str(exc))
        except ValueError as exc:
            st.error(f"Document or response validation error: {exc}")
        except RuntimeError as exc:
            st.error(str(exc))
        except Exception as exc:
            st.error(f"An unexpected error occurred during analysis: {exc}")

    if st.session_state.analysis_results is not None:
        findings = st.session_state.analysis_results
        source_name = st.session_state.analyzed_filename or "prd_document"

        st.divider()
        render_dashboard(findings)

        st.divider()
        render_corrections(findings)

        st.divider()
        st.subheader("Download Analysis Report")
        report_markdown = build_markdown_report(source_name, findings)
        st.download_button(
            label="Download Report (.md)",
            data=report_markdown,
            file_name=f"{Path(source_name).stem}_prd_analysis.md",
            mime="text/markdown",
        )


if __name__ == "__main__":
    main()