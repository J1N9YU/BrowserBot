# BrowserBot

A **controlled browser** that opens Chromium in headed mode and logs every user interaction — clicks, dropdown selections, text input, form submissions, navigation — to structured JSONL log files.

Built with [Playwright](https://playwright.dev/python/).

## Features

- ✅ Real-time interaction logging (click, input, change, submit, navigation)
- ✅ Clean CSS selector generation for clicked elements
- ✅ Timestamps with session-relative offsets
- ✅ Persistent browser profiles (cookies/sessions across runs)
- ✅ New tab / popup handling
- ✅ JSONL output for easy parsing and analysis

## Quick Start

```bash
# Install
pip install playwright
playwright install chromium

# Run
python3 controlled_browser.py --url https://www.google.com
```

All interactions are logged to `logs/session_<timestamp>.jsonl` automatically.

## Usage

```
python3 controlled_browser.py [OPTIONS]

Options:
  --url URL             Starting URL (default: about:blank)
  --log-dir DIR         Log output directory (default: logs/)
  --headless            Run without visible window (testing)
  --width WIDTH         Window width (default: 1280)
  --height HEIGHT       Window height (default: 720)
  --user-data-dir DIR   Chrome user data directory
```

## Log Format

Each line in the `.jsonl` file is a JSON object representing one event:

```json
{
  "type": "click",
  "tag": "button",
  "id": "submit-btn",
  "classes": ["btn", "primary"],
  "text": "Submit",
  "coords": { "x": 450, "y": 320 },
  "selector": "button#submit-btn.btn.primary",
  "pageUrl": "https://example.com/form",
  "_offset": 12.345
}
```

### Event Types

| Type          | Trigger                      |
|---------------|------------------------------|
| `click`       | Mouse click (capture phase)  |
| `input`       | Keyboard input in fields     |
| `change`      | Dropdown/checkbox changes    |
| `submit`      | Form submission (with data)  |
| `contextmenu` | Right-click                  |
| `navigation`  | Page URL/title change        |
| `_session_start` | Session begin marker     |
| `_session_end`   | Session end summary      |

## Project Structure

```
BrowserBot/
├── controlled_browser.py   # Main application
├── requirements.txt        # Python dependencies
├── .gitignore
├── logs/                   # Session logs (auto-created)
└── README.md
```

## License

MIT
