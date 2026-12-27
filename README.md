# Requirement to user stories

A small demo app. A chatbot interviews a project manager about a requirement in everyday
language, then writes user stories for frontend and backend engineers.

## What it does

- **Chat tab:** asks one simple question at a time, summarises, then creates 4 to 8 stories.
  To change a saved story, type its number and the change, such as `US-2: assign it to Sam`.
- **User stories tab:** Frontend and Backend columns, newest first, with a status, an
  assignee, a search by assignee, and a delete button on each story.

## Run it on Windows

You need Python 3.13 and a Gemini API key from https://aistudio.google.com/apikey.

1. Save the key: open **Edit environment variables for your account** from the Start menu,
   and add a user variable named `GEMINI_API_KEY`. Never put the key in the code.
2. Open a new PowerShell window in this folder and run:

   ```powershell
   python -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   .\.venv\Scripts\python.exe -m streamlit run app.py
   ```

3. Open http://localhost:8501. Press Ctrl+C in PowerShell to stop the app.

## Files

- `ai.py`: all the Gemini calls
- `app.py`: the screens, plus loading and saving stories
- `stories.json`: the saved stories. It is created by the app and is not uploaded to GitHub.

## Good to know

- There is no login. Anyone who can open the app can read, change and delete stories.
- Google may use free-tier content to improve its products, so do not enter confidential
  information.
- To clear all stories, delete `stories.json`.
