# KAVACH design system — refinement V5

Mode: Operate. This is a deliberate refinement of the established royal-blue identity, not a replacement world. The signature is the coordinated deep-navy access panel and royal-blue selected operational navigation, while controls remain standard accessible web controls.

## System
- Royal blue #002FA7 — primary actions, focus, active selection.
- Navy #092754 — identity, emphasis, account context panel.
- Ink #182334 and muted #536173 — reading hierarchy.
- Surface #FFFFFF, background #F4F6FA, borders #D4DDE8; control border #8392A5.
- State colour: #17543B on #E8F4ED positive, #76541C on #FFF3DA pending, #992C29 on #FCECEA negative. State names always remain visible as text.
- Self-hosted IBM Plex Sans for Latin and Noto Sans script-specific fonts for Devanagari, Bengali, Gujarati, Gurmukhi, Odia, Tamil, Telugu, Kannada, Malayalam, Ol Chiki, Meetei Mayek and Arabic. Unicode-range loading and font-display:swap avoid external font requests. Licenses included. Other code points fall back to system fonts.
- Base text 16px, secondary 14px, table text 14px, headings fluid relative to viewport. Use tabular digits for quantities.
- Spacing base 4px; typical steps 8, 12, 16, 24, 32px. Control radius 6px, panels 12px, entry 16px. Use borders rather than decorative shadows.
- Touch targets 44px minimum for controls; visible keyboard focus and a skip link. No continuous ornamental motion. Respect reduced-motion preference.

## Layout
Account: single clear account task; Create account and Sign in remain separate; OTP and reset paths accessible. Desktop side panel explains real role workflows; mobile form comes first. Input errors persist inside the form and password reveal is explicit.

Staff: left task navigation at desktop, native section dropdown on narrow screens. Current programme scope above the content. Farmer: two task tabs, accessible language selector and offer records. Use panels for genuinely distinct data sets, horizontal scrolling only for dense tables. All available role-restricted operations are preserved.

## Files
`backend/static/style.css`, `backend/static/fonts.css`, `backend/static/app.js`, `backend/static/index.html` are the source of truth. Keep role gating and API calls in the connected frontend, do not simulate them.

## Verification status
The Impeccable engine context command timed out. V6 adds beta labels and pilot/shared-phone copy without redesign. The real Chromium smoke test checks the mobile login copy and desktop workflow; comprehensive device, visual, accessibility and native-language review remain pending. 
