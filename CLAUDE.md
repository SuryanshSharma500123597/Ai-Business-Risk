# AI Business Risk: project instructions

## Design: website and Android app are separate

| | Website | Android app |
|---|---|---|
| Code | `frontend/` (React, TypeScript, Vite, plain CSS) | `mobile/` (Flutter; see `mobile/README.md`) |
| Design guide | `frontend/DESIGN_SYSTEM.md` and `.claude/skills/ai-business-risk-website-designer/` | `.claude/skills/ai-business-risk-mobile-designer/` |
| Accent | teal (existing branding) | as defined in the mobile skill |

- The `ai-business-risk-mobile-designer` skill is **only** for the Flutter/Android app: screens,
  widgets, navigation, animations, mobile UI/UX and the app's API integration. Do not use it as the
  implementation guide for the website, and do not turn it into a website skill.
- Website work follows the existing architecture with web-native components, CSS, responsive
  layouts and interactions. Do not copy Flutter widgets or Dart patterns into it.
- Shared in concept only: product name and logo, risk category colours and labels, typography
  direction, visual hierarchy and general design principles. Each side implements them itself.
- Do not merge the two codebases or mix React/CSS with Flutter/Dart.
- Do not change backend or ML architecture for design reasons.
- Android development was approved on 2026-12-06. Tools are in `E:\dev` (`. E:\dev\env.ps1`).
