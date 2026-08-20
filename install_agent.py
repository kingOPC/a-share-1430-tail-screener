import os
import subprocess

py_path = subprocess.check_output(['which', 'python3']).decode().strip()

plist_content = f'''<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>com.gemini.tailscreener</string>
    <key>ProgramArguments</key>
    <array>
        <string>{py_path}</string>
        <string>/Users/kingopc/Desktop/Gemini/cron_run.py</string>
        <string>--token</string>
        <string>a10d47b245b22b934471e9065105bb7c334792b42f9a39079e8dead4</string>
    </array>
    <key>StartCalendarInterval</key>
    <array>
        <dict><key>Weekday</key><integer>1</integer><key>Hour</key><integer>14</integer><key>Minute</key><integer>30</integer></dict>
        <dict><key>Weekday</key><integer>2</integer><key>Hour</key><integer>14</integer><key>Minute</key><integer>30</integer></dict>
        <dict><key>Weekday</key><integer>3</integer><key>Hour</key><integer>14</integer><key>Minute</key><integer>30</integer></dict>
        <dict><key>Weekday</key><integer>4</integer><key>Hour</key><integer>14</integer><key>Minute</key><integer>30</integer></dict>
        <dict><key>Weekday</key><integer>5</integer><key>Hour</key><integer>14</integer><key>Minute</key><integer>30</integer></dict>
    </array>
    <key>WorkingDirectory</key>
    <string>/Users/kingopc/Desktop/Gemini</string>
    <key>StandardOutPath</key>
    <string>/Users/kingopc/Desktop/Gemini/tail_screener.log</string>
    <key>StandardErrorPath</key>
    <string>/Users/kingopc/Desktop/Gemini/tail_screener.log</string>
</dict>
</plist>'''

launch_dir = os.path.expanduser('~/Library/LaunchAgents')
os.makedirs(launch_dir, exist_ok=True)
plist_path = os.path.join(launch_dir, 'com.gemini.tailscreener.plist')

with open(plist_path, 'w', encoding='utf-8') as f:
    f.write(plist_content)

subprocess.run(['launchctl', 'unload', plist_path], capture_output=True)
subprocess.run(['launchctl', 'load', plist_path])
print('✅ macOS 原生服务 (LaunchAgent) 已成功激活并在后台注册！')
