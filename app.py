"""Gradio front end for Proofdeck, for deployment as a single web service (e.g. Render).

Each browser session gets its own throwaway project directory. Only the
state/inspection subcommands are exposed. `spike` (runs arbitrary commands) and
`grade` (executes pack scripts) are deliberately NOT reachable from the web.
"""

from __future__ import annotations

import contextlib
import io
import os
import shutil
import tempfile

import gradio as gr

# Keep the run registry out of $HOME; must be set before proofdeck reads it.
os.environ.setdefault(
    "PROOFDECK_REGISTRY", os.path.join(tempfile.gettempdir(), "proofdeck_registry.jsonl")
)

from proofdeck import cli, state  # noqa: E402

COMMANDS = {
    "new — create a run": ["new", "--pack", "demo"],
    "status": ["status"],
    "ledger — claim ledger": ["ledger"],
    "mirror — show the Mirror": ["mirror"],
    "verdict — show the Verdict": ["verdict"],
    "lint": ["lint"],
    "approve mirror": ["approve", "mirror"],
}


def run(command: str, stage: str, project: str | None):
    """Run one whitelisted subcommand inside this session's temp project."""
    project = project or tempfile.mkdtemp(prefix="proofdeck_")
    if command == "advance — move to stage":
        argv = ["advance", "--to", stage]
    else:
        argv = list(COMMANDS[command])
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = cli.main(argv + ["--project", project])
        except SystemExit as exc:  # argparse errors
            code = exc.code
        except Exception as exc:  # surface errors in the UI instead of a 500
            print(f"{type(exc).__name__}: {exc}", file=err)
            code = 1
    text = out.getvalue()
    if err.getvalue():
        text += "\n[stderr]\n" + err.getvalue()
    return f"$ proofdeck {' '.join(argv)}\n(exit {code})\n\n{text}".rstrip(), project


def reset(project: str | None):
    if project:
        shutil.rmtree(project, ignore_errors=True)
    return "Session cleared.", None


with gr.Blocks(title="Proofdeck") as demo:
    gr.Markdown(
        "# Proofdeck\n"
        "Multi-agent work where nothing counts without proof. This demo drives the "
        "Proofdeck CLI inside a throwaway sandbox: start with **new**, then inspect "
        "the run. State is per-session and not persisted."
    )
    project_state = gr.State(None)
    with gr.Row():
        command = gr.Dropdown(
            list(COMMANDS) + ["advance — move to stage"],
            value="new — create a run",
            label="Command",
        )
        stage = gr.Dropdown(list(state.STAGES), value="research", label="Stage (for advance)")
    with gr.Row():
        go = gr.Button("Run", variant="primary")
        clear = gr.Button("Reset session")
    output = gr.Textbox(label="Output", lines=18, interactive=False)
    go.click(run, [command, stage, project_state], [output, project_state])
    clear.click(reset, [project_state], [output, project_state])

if __name__ == "__main__":
    demo.queue().launch(
        server_name="0.0.0.0", server_port=int(os.environ.get("PORT", 7860))
    )
