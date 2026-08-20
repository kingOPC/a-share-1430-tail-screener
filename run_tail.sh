#!/bin/bash
export PATH="$HOME/.pyenv/shims:$HOME/.pyenv/bin:/usr/local/bin:/opt/homebrew/bin:$PATH"
cd "$HOME/Gemini"
/Users/kingopc/.pyenv/shims/python3 -u run_tail_screener_1430.py >> "$HOME/Gemini/auto_task.log" 2>&1
