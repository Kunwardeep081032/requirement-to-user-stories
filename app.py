"""The Streamlit screens. All Gemini calls are in ai.py."""

import json
import re
import uuid
from datetime import datetime
from pathlib import Path

import streamlit as st

import ai

STORIES_FILE = Path(__file__).with_name("stories.json")
MESSAGES_BEFORE_STORIES = 5  # The requirement plus about 4 or 5 answers.
# Jira's colours: grey = to do, blue = in progress, green = done.
STATUS_COLORS = {
    "Ready for dev": "gray",
    "In progress": "blue",
    "Code review": "blue",
    "Ready for testing": "blue",
    "Final review": "blue",
    "Deployment queue": "blue",
    "Merged": "green",
}
STATUSES = list(STATUS_COLORS)


def load_stories():
    if not STORIES_FILE.exists():
        return []
    stories = json.loads(STORIES_FILE.read_text(encoding="utf-8"))
    # Stories saved by an earlier version have no id or number, so give them one.
    if any("id" not in story or "number" not in story for story in stories):
        for story in stories:
            story.setdefault("id", uuid.uuid4().hex)
            if "number" not in story:
                story["number"] = next_number(stories)
        save_stories(stories)
    return stories


def next_number(stories):
    return max((story.get("number", 0) for story in stories), default=0) + 1


def save_stories(stories):
    text = json.dumps(stories, indent=2, ensure_ascii=False)
    STORIES_FILE.write_text(text, encoding="utf-8")


def update_story(story_id, changes):
    stories = load_stories()
    for story in stories:
        if story["id"] == story_id:
            story.update(changes)
    save_stories(stories)


def save_field(story_id, field):
    """Save the status or assignee just changed on a story."""
    update_story(story_id, {field: st.session_state[f"{field}-{story_id}"].strip()})


def delete_story(story_id):
    save_stories([story for story in load_stories() if story["id"] != story_id])


def show_text(text):
    """Show text as Markdown. Escaping $ stops prices being drawn as maths."""
    st.markdown(text.replace("$", r"\$"))


def find_story(number):
    return next((s for s in load_stories() if s["number"] == number), None)


def mentioned_story_number(text):
    """Return 3 for text such as "US-3", "us3" or "story 3", or None."""
    match = re.search(r"\b(?:US-?|story\s+(?:number\s+)?#?)(\d+)\b", text, re.IGNORECASE)
    return int(match.group(1)) if match else None


def show_chat_tab():
    if st.session_state.edit:
        show_edit_chat(st.session_state.edit)
    else:
        show_interview(st.session_state.messages)

    text = st.chat_input("Type your requirement or answer, or a change such as: US-3 ...")
    if not text:
        return

    message = {"role": "user", "content": text}
    number = mentioned_story_number(text)
    edit = st.session_state.edit
    if number and not (edit and edit["number"] == number):
        story = find_story(number)
        if not story:
            st.error(f"There is no story US-{number}. Check the User stories tab.")
            return
        st.session_state.edit = {"number": number, "original": story, "messages": [message]}
    elif edit:
        edit["messages"].append(message)
    else:
        st.session_state.messages.append(message)
    st.rerun()


def show_edit_chat(edit):
    """Chat about one existing story. This is kept apart from the interview."""
    messages = edit["messages"]
    story = find_story(edit["number"])
    if not story:
        st.session_state.edit = None
        st.rerun()

    st.info(f"Editing US-{story['number']}: {story['title']}")
    with st.chat_message(messages[-1]["role"]):
        show_text(messages[-1]["content"])

    if messages[-1]["role"] == "user":
        try:
            with st.spinner("Updating the story..."):
                reply, new_fields = ai.edit_story(edit["original"], story, messages)
        except ai.AIError as error:
            st.error(str(error))
            st.button("Try again")
        else:
            changed = [name for name, new in new_fields.items() if story.get(name, "") != new]
            update_story(story["id"], {name: new_fields[name] for name in changed})
            names = ", ".join(name.replace("_", " ") for name in changed)
            note = f"Saved changes to: {names}." if changed else "Nothing was changed."
            messages.append({"role": "assistant", "content": f"{reply}\n\n*{note}*"})
            st.rerun()

    st.button("Done editing", on_click=lambda: st.session_state.update(edit=None))


def show_interview(messages):
    if not messages:
        with st.chat_message("assistant"):
            st.write("Hi! In your own words, what would you like built?")

    # Show only the latest message. The full chat stays in memory, because the bot and
    # the user stories need the earlier answers.
    for message in messages[-1:]:
        with st.chat_message(message["role"]):
            show_text(message["content"])

    # If the last message is from the project manager, it is the bot's turn.
    if messages and messages[-1]["role"] == "user":
        try:
            with st.spinner("Thinking..."):
                reply = ai.next_interview_message(messages)
        except ai.AIError as error:
            st.error(str(error))
            st.button("Try again")  # A click reruns the page, which retries the call.
        else:
            messages.append({"role": "assistant", "content": reply})
            st.rerun()

    show_create_button(messages)


def show_create_button(messages):
    answers = [m for m in messages if m["role"] == "user"]
    if len(answers) < MESSAGES_BEFORE_STORIES or messages[-1]["role"] == "user":
        return

    # Once this chat has been turned into stories, wait for a new message before
    # offering the button again. Otherwise a second click would add duplicates.
    if st.session_state.get("stories_made_at") == len(messages):
        st.success("Stories created. Open the User stories tab to see them.")
        return

    if st.button("Create user stories", type="primary"):
        try:
            with st.spinner("Writing user stories..."):
                new_stories = ai.create_stories(messages)
        except ai.AIError as error:
            st.error(str(error))
            return
        stories = load_stories()
        created = datetime.now().isoformat(timespec="seconds")
        for story in new_stories:
            story["created"] = created
            story["number"] = next_number(stories)
            story["id"] = uuid.uuid4().hex
            story["status"] = STATUSES[0]
            story["assignee"] = ""
            stories.append(story)
        save_stories(stories)
        st.session_state.stories_made_at = len(messages)
        st.rerun()


def show_story(story):
    # The saved file decides what the two boxes show, including after a chat edit.
    st.session_state[f"status-{story['id']}"] = story["status"]
    st.session_state[f"assignee-{story['id']}"] = story.get("assignee", "")

    with st.container(border=True):
        st.subheader(f"US-{story['number']} · {story['title']}")
        if "created" in story:
            created = datetime.fromisoformat(story["created"])
            st.caption(f"Created {created:%d %b %Y, %H:%M}")
        st.badge(story["status"], color=STATUS_COLORS[story["status"]])
        st.selectbox(
            "Status",
            STATUSES,
            key=f"status-{story['id']}",
            on_change=save_field,
            args=(story["id"], "status"),
        )
        st.text_input(
            "Assignee",
            placeholder="Unassigned",
            key=f"assignee-{story['id']}",
            on_change=save_field,
            args=(story["id"], "assignee"),
        )
        show_text(
            f"**As a** {story['as_a']}, **I want** {story['i_want']}, "
            f"**so that** {story['so_that']}"
        )
        show_text(story["summary"])
        st.markdown("**Technical notes**")
        show_text("\n".join(f"- {note}" for note in story["technical_notes"]))
        st.markdown("**Acceptance criteria**")
        show_text("\n".join(f"- {item}" for item in story["acceptance_criteria"]))
        with st.popover("Delete"):
            st.write("Delete this story? This can't be undone.")
            st.button(
                "Yes, delete",
                key=f"delete-{story['id']}",
                on_click=delete_story,
                args=(story["id"],),
            )


def show_stories_tab():
    stories = load_stories()
    if not stories:
        st.info("No user stories yet. Finish a chat, then click Create user stories.")
        return

    search = st.text_input("Search by assignee", placeholder="Type a name").strip()
    if search:
        stories = [
            story
            for story in stories
            if search.lower() in story.get("assignee", "").lower()
        ]
        if not stories:
            st.info("No stories are assigned to that name.")
            return

    # Newest first. Stories saved before dates were added have none, so they go last.
    stories.sort(key=lambda s: (s.get("created", ""), s["number"]), reverse=True)

    for team, column in zip(["Frontend", "Backend"], st.columns(2)):
        with column:
            st.header(team)
            for story in stories:
                if story["team"] == team:
                    show_story(story)


st.set_page_config(page_title="Requirement to user stories", layout="wide")
st.title("Requirement to user stories")

if "messages" not in st.session_state:
    st.session_state.messages = []
if "edit" not in st.session_state:
    st.session_state.edit = None

chat_tab, stories_tab = st.tabs(["Chat", "User stories"])

with chat_tab:
    show_chat_tab()

with stories_tab:
    show_stories_tab()
