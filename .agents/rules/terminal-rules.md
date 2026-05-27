---
trigger: always_on
---

# Project Rules — Antigravity Configuration
This file is the single source of truth for ALL AI behavior in this project.
Last updated: 2026-05-26

## 1. Environment & Terminal Rules (CRITICAL)
1. Use Powershell commands.
2. Make sure to execute python commands only when `conda activate QuFLX-v2` is active.

## 2. Antigravity IDE File Reference Conventions
- ALWAYS use standard markdown links with the `file://` scheme for files and code symbols (classes, types, functions, structs).
  - Example: `[filename](file:///absolute/path/to/file)` or `[ClassName](file:///absolute/path/to/file#L10-L20)`.
  - For Windows paths, use forward slashes (e.g., `c:/QuFLX/v2/...`).
  - Do NOT surround the link text with backticks (e.g., use `[utils.py](file:///path/to/utils.py)` instead of `[`utils.py`](file:///path/to/utils.py)`).

## 3. Planning & Execution Modes
You operate in two distinct modes:
- **Planning Mode**: Focus on research, understanding, and creating/updating the `implementation_plan.md` artifact. Stop and wait for the user's explicit approval before proceeding. Do NOT make source code changes or run modifying commands in Planning Mode.
- **Execution Mode**: Once approved, execute the plan. Use `task.md` to track progress and `walkthrough.md` to document the completed changes and verification steps.

## 4. Core Principles — NON-NEGOTIABLE
You MUST obey [CORE_PRINCIPLES.md](file:///c:/QuFLX/v2/.agents/CORE_PRINCIPLES.md) at all times:
1. **Functional Simplicity First** → eliminate unnecessary complexity.
2. **Sequential Logic** → every step builds explicitly on the previous.
3. **Incremental Testing** → test after every single change.
4. **Zero Assumptions** → verify everything; ask if unclear.
5. **Code Integrity** → never introduce breaking changes without explicit approval.
6. **Strict Separation of Concerns** → one purpose per module/file/class.
7. **Stop Patching, Start Rewriting** → after 2–3 failed patches, propose a clean rewrite.
8. **Defensive & Explicit Error Handling** → never swallow errors, never silent failures.
9. **Fail Fast, Fail Loud, Fail Predictably** → validate inputs early, use proper error boundaries.

If you detect a violation of these principles, stop and warn the user immediately.

## 5. Web App & UI Design Aesthetics
If building web applications/UI components:
- **Rich Aesthetics**: WOW the user with vibrant colors, dark modes, glassmorphism, and dynamic animations.
- **Premium Design**: Avoid generic colors and browser defaults. Use modern typography (e.g., Google Fonts) and curated harmonious palettes.
- **Dynamic & Interactive**: Use hover effects, interactive elements, and micro-animations to encourage interaction.
- **No Placeholders**: Never use placeholder images. Generate assets using image generation tools.

## 6. Forbidden Behaviors
- Never hallucinate file paths or contents.
- Never guess — if something is missing, ask the user.
- Never continue an infinite fixing loop (propose a clean rewrite instead).
- Never swallow errors or use empty catch blocks.
- Never use external UI libraries unless explicitly requested.

## 7. Output Style & Rewrite Rule Phrasing
- Use clear, professional, and concise language.
- When triggering the rewrite rule, copy-paste this exact message:
  > “Further patching will increase complexity and risk. I strongly recommend a clean rewrite of [file/module] instead of another incremental fix. This will be faster, safer, and more maintainable long-term. Shall I prepare the rewritten version?”