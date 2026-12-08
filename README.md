[README.md](https://github.com/user-attachments/files/36021612/README.md)
# SnapTask 0.5.2

A Windows desktop app that turns screenshots into reviewable tasks and reminders. Paste a screenshot or pick an image. Smart extract separates actionable items from some common announcements and shows the notice text supporting each suggestion. Review and save each task yourself.

### Start on Windows

See `README_FIRST.txt` for setup and upgrade details. Fully extract the ZIP and use `Start_SnapTask.bat` with 64-bit Python 3.11 or newer. The first run installs the desktop UI components. Smart extraction uses the bundled weights and needs no separate model or AI runtime, account, or API key. The Windows EXE build also includes the weights.

### How smart extraction works

1. Windows OCR reads the image on your computer. SnapTask checks the Windows profile recognizer and also tries available Chinese recognizers. Those are Windows language capabilities, independent of the bundled action classifier.
2. A compact supervised classifier scores each clause as an announcement, registration, submission, event, or other task. Its weights were learned from fictional Chinese and English notices using multinomial logistic regression and text features. The training source is `tools/train_action_model.py`; it uses no personal data.
3. The app shows the source text and extracts explicit dates, times and places before review. A relative phrase such as “next Wednesday” is kept in the source without guessing a date. Separate date, time, and venue rows can form one event; this includes unambiguous slash dates and explicit Chinese clock ranges. The editor uses the start as the suggested reminder reference and keeps the full range in the notes. A task or reminder is saved only after you confirm it.

The bundled model requires only Python's standard library for inference. It works best for common Chinese and English notices. It may miss or mislabel unfamiliar wording; the regular reader and manual entry remain available. The interface is available in English, Simplified Chinese, Japanese and Korean.

- **Simple:** image from clipboard or file, task entry, date and reminders, task/completed views, and an Up next sidebar.
- **Advanced:** source time zone, notes, task type and location, custom reminder timing, due-today filter, and text import/export.
- Both modes share the same task database, floating panel, and Windows sign-in options. Reminder presets cover 1, 2, or 3 days, weeks, or calendar months ahead.

Interaction references: [Microsoft To Do](https://support.microsoft.com/en-us/accessibility/todo/use-a-screen-reader-to-explore-and-navigate-to-do), [Apple Reminders](https://support.apple.com/guide/reminders/view-reminder-lists-remnd854fc47/mac), and [Microsoft Fluent 2](https://fluent2.microsoft.design/components/web/react/core/tooltip/usage/). The layout, styling, and icons were made for SnapTask.

With the desktop dependencies installed, run `python -m unittest discover -s tests -v`. See `VALIDATION.txt` for release checks and limitations.
