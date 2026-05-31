Task: Refactor the frontend indicators system in QuFLX-v2 to improve chart performance and UX while keeping AI context quality intact.

Project context: Read .agent-memory/ folder (productContext.md, activeContext.md, systemPatterns.md, techContext.md, progress.md) and the attached full document "QuFLX-v2: Frontend Indicators Refactor & AI Context Optimization Plan".

Target outcome:
- Oscillator visibility is persisted in settings.
- Only one shared oscillator container is used instead of multiple panes.
- CCI and Stochastic are removed from the UI by default (but kept in backend).
- AI context (buildAiContext) is trimmed to visible indicators only.
- Chart loads faster and cleaner.

Files to edit/create:
- gui/Dashboard/src/store/settingsStore.js
- gui/Dashboard/src/components/OscillatorPanel.jsx
- gui/Dashboard/src/components/IndicatorSettingsModal.jsx
- gui/Dashboard/src/components/ChartWorkspace.jsx
- gui/Dashboard/src/config/chartOptions.js
- gui/Dashboard/src/utils/aiContext.js
- gui/Dashboard/src/components/OscillatorContainer.jsx (new)

First, produce a clear implementation plan / artifact listing every file change and the exact modifications.

After I review and approve the plan, execute the changes safely.

Constraints:
- Do not touch any backend files.
- Do not remove CCI/Stochastic from backend pipeline.
- Preserve all AI functionality in Ask AI Modal and AI Insights Panel.
- Ask before deleting files or running commands.

Begin by outputting the implementation plan artifact.