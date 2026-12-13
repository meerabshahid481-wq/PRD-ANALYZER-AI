# PRD Analyzer AI

An AI-powered application that analyzes Product Requirements Documents (PRDs) and helps identify potential requirement-quality issues.

## About the Project

PRD Analyzer AI is a beginner-friendly Software Engineering project designed to explore how Artificial Intelligence can support requirements analysis.

It examines requirements and helps identify issues that may affect their clarity, completeness, consistency and testability.

## Features

- Upload and analyze PRD documents.
- Identify ambiguous requirements.
- Detect incomplete requirements.
- Highlight potentially contradictory requirements.
- Identify non-testable requirements.
- Detect potential duplicate requirements.
- Generate explanations and improvement suggestions.
- Help generate clarification questions.

*Only retain features that are implemented and working in your version.*

## Technologies Used

- Python
- Streamlit
- Google Gemini API (if enabled)
- PyPDF
- python-docx
- python-dotenv

## Project Structure

- `app.py` — Main Python application.
- `prompt.txt` — Instructions for the AI analyzer.
- `.env` — Local API configuration (not included in the repository).
- `.gitignore` — Excludes sensitive and unnecessary files.

## Installation and Setup

1. Clone this repository.
2. Create and activate a Python virtual environment.
3. Install the required dependencies.
4. Configure your authorized API key in a local `.env` file if using the Gemini integration.
5. Run the application.

Install dependencies:

```bash
pip install streamlit google-genai python-dotenv pypdf python-docx
```

Run:

```bash
streamlit run app.py
```

## Learning Outcomes

Through this project, I explored:

- Python application development.
- AI and prompt engineering.
- Document processing.
- API integration.
- Requirements Engineering.
- Building web interfaces with Streamlit.

## Future Improvements

- More advanced requirement validation.
- Improved analysis reports.
- Additional document formats.
- Better testing and evaluation.
- More detailed requirement traceability features.

## Author

Developed as a learning and portfolio project.