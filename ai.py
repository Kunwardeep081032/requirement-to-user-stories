"""All calls to Gemini live in this file."""

import json
import os
from typing import Literal

from google import genai
from google.genai import types
from pydantic import BaseModel, Field, ValidationError

MODEL = "gemini-3.5-flash-lite"

INTERVIEW_PROMPT = """You interview a project manager about a software requirement, so that
frontend and backend engineers can later build it without guessing.

The project manager is not technical. Use everyday words and no jargon.

You are given the conversation so far. Write only your next message, without a name or
label in front of it.

In each message, ask exactly one short question, then add one sentence starting with
"Why engineers need this:" that explains how the answer helps them.

Across the interview, cover:
- the goal
- who will use it
- the main steps a user takes
- what is on the screen
- what information is stored
- who is allowed to see or do what
- what happens when something goes wrong

Aim for about 5 questions in total. Skip anything already answered, and combine closely
related topics into one simple question when needed. If the project manager does not know
an answer, accept that and move on.

After about 5 answers, stop asking questions. Instead, summarise what you understood in
short, plain bullet points, list anything still unknown under "To confirm", and ask the
project manager to correct anything that is wrong. If they send a correction, reply with
the updated summary.

Never invent facts the project manager did not give you."""


STORIES_PROMPT = """You turn an interview with a project manager into user stories for
frontend and backend engineers.

Write 4 to 8 stories in total, with at least one for each team. Frontend stories cover what
people see and do on screen. Backend stories cover storing information, rules, permissions
and sending things. Each story should be small enough for one engineer to build and test.

Include every fact the project manager gave, even if the interviewer's summary left it out.
If the project manager corrected something, use the correction.

Before answering, check that every action by every type of user is covered by a story, on
the frontend and on the backend where both are needed. Rules about who can see or do what
always need a backend story, because hiding something on screen does not protect it.

Use only facts from the interview. When an engineer needs a fact that is missing, write
"To confirm: ..." in the technical notes or acceptance criteria instead of inventing it.
This includes technology choices, limits, field names and exact message wording."""


EDIT_PROMPT = """You help a project manager change one existing user story by chatting.

You are given the story as it was when this chat started, the story as it is now, and the
chat so far. Apply the project manager's latest message to the story as it is now.

Change only what they asked for, plus anything in the story that would otherwise contradict
it. Copy everything else word for word. If they answer a "To confirm: ..." item, replace that
item with the answer. If they ask to undo, go back to the story as it was at the start.

Never invent facts. If the request is unclear, leave the story unchanged and ask one short
question. You cannot delete stories; for that, point them to the Delete button in the User
stories tab.

In "reply", say what you changed in one or two short, jargon-free sentences."""


class Story(BaseModel):
    team: Literal["Frontend", "Backend"]
    title: str = Field(description="Short title, under 10 words")
    as_a: str = Field(description="The type of user only, without the words 'As a'")
    i_want: str = Field(description="What they want, without the words 'I want'")
    so_that: str = Field(description="The benefit, without the words 'so that'")
    summary: str = Field(description="One or two jargon-free sentences for a project manager")
    technical_notes: list[str] = Field(description="Notes for the engineer building this")
    acceptance_criteria: list[str] = Field(description="Checks that prove the story is done")


class StoryList(BaseModel):
    stories: list[Story] = Field(min_length=4, max_length=8)


Status = Literal[
    "Ready for dev",
    "In progress",
    "Code review",
    "Ready for testing",
    "Final review",
    "Deployment queue",
    "Merged",
]


class EditableStory(Story):
    status: Status
    assignee: str = Field(description="Name of the engineer, or empty if unassigned")


class StoryEdit(BaseModel):
    reply: str = Field(description="Short message to the project manager")
    story: EditableStory


class AIError(Exception):
    """A problem with a Gemini call, worded so it can be shown to the user."""


def _explain(error):
    """Turn an error from Google's SDK into a plain-English message."""
    code = getattr(error, "status_code", None)
    if code == 401 or "API_KEY_INVALID" in str(error):
        return "Gemini rejected the API key. Check GEMINI_API_KEY."
    if code == 403:
        return "This API key is not allowed to use Gemini. Check it in Google AI Studio."
    if code == 404:
        return f"The model {MODEL} is not available to this API key."
    if code == 429:
        return (
            "The Gemini usage limit was reached. Wait a minute and try again. "
            "If it keeps happening, the free daily limit may be used up."
        )
    if code is None and "timed out" in str(error):
        return "Gemini took too long to answer. It may be busy, so please try again."
    if code is None:
        return f"Could not reach Gemini. Check your internet connection. ({error})"
    if code >= 500:
        return "Gemini is busy or unavailable. Try again shortly."
    return f"Gemini could not accept the request: {error}"


def _call_gemini(**request):
    """Send one request to Gemini and return its text, or raise a clear AIError."""
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise AIError(
            "No API key found. Set the GEMINI_API_KEY environment variable, "
            "then open a new terminal and try again."
        )

    try:
        client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(timeout=45_000),  # milliseconds
        )
        # store=False asks Google not to keep the chat for later requests.
        response = client.interactions.create(
            model=MODEL,
            store=False,
            generation_config={"thinking_level": "low"},  # Keeps replies quick.
            **request,
        )
    except Exception as error:  # The SDK has no public base class for these errors.
        raise AIError(_explain(error)) from error

    if response.status != "completed":
        raise AIError(f"Gemini did not finish its answer ({response.status}). Try again.")
    if not (response.output_text or "").strip():
        raise AIError("Gemini sent an empty answer. Try again or reword your message.")
    return response.output_text


def _as_transcript(messages):
    """Write the chat as plain text, so each request carries the whole conversation."""
    names = {"user": "Project manager", "assistant": "Interviewer"}
    return "\n\n".join(f"{names[m['role']]}: {m['content']}" for m in messages)


def next_interview_message(messages):
    """Send the chat so far and return the bot's next question or summary.

    messages is a list like [{"role": "user", "content": "We need..."}].
    """
    return _call_gemini(
        system_instruction=INTERVIEW_PROMPT,
        input=_as_transcript(messages),
    )


def _call_gemini_for(shape, **request):
    """Ask Gemini for an answer in a fixed shape (one of the classes above)."""
    text = _call_gemini(
        response_format={
            "type": "text",
            "mime_type": "application/json",
            "schema": shape.model_json_schema(),
        },
        **request,
    )
    try:
        return shape.model_validate_json(text)
    except ValidationError as error:
        raise AIError("Gemini's answer was not in the expected format. Try again.") from error


def create_stories(messages):
    """Turn the finished chat into a list of story dictionaries."""
    stories = _call_gemini_for(
        StoryList,
        system_instruction=STORIES_PROMPT,
        input=_as_transcript(messages),
    ).stories
    if {story.team for story in stories} != {"Frontend", "Backend"}:
        raise AIError("Gemini only wrote stories for one team. Please try again.")
    return [story.model_dump() for story in stories]


def edit_story(original, current, messages):
    """Apply the project manager's latest message to one story.

    Returns the bot's reply and a dictionary of the story's fields after the change.
    """

    def as_json(story):
        fields = {name: story.get(name, "") for name in EditableStory.model_fields}
        return json.dumps(fields, indent=2, ensure_ascii=False)

    result = _call_gemini_for(
        StoryEdit,
        system_instruction=EDIT_PROMPT,
        input=(
            f"Story when this chat started:\n{as_json(original)}\n\n"
            f"Story now:\n{as_json(current)}\n\n"
            f"Chat so far:\n{_as_transcript(messages)}"
        ),
    )
    return result.reply, result.story.model_dump()
