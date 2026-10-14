#!/usr/bin/env python3
"""Demo: send a test message to FPT Chat user/group.

Usage:
  export AGENTOPS_FPTCHAT_ENABLED=true
  export AGENTOPS_FPTCHAT_BASE_URL='https://api-chat.fpt.com/bot-external-api/ext-bot'
  export AGENTOPS_FPTCHAT_BOT_TOKEN='<bot:token>'
  python scripts/demo_fptchat_send.py --recipient khoipd@fpt.com --text 'Hello'
"""
import argparse
import sys
from services.integrations.fptchat import FPTChatClient

p = argparse.ArgumentParser()
p.add_argument('--recipient', help='User email (or use --group)')
p.add_argument('--group', help='Group ID (alternative to --recipient)')
p.add_argument('--text', required=True)
p.add_argument('--health-only', action='store_true', help='Only check bot health')
args = p.parse_args()

client = FPTChatClient()

# Health check first
healthy = client.health_check()
print(f'Bot health: {"OK" if healthy else "FAIL — token may be invalid"}', file=sys.stderr)

if args.health_only:
    sys.exit(0 if healthy else 1)

if not healthy:
    sys.exit(1)

if args.recipient:
    resp = client.send_message(user_emails=[args.recipient], text=args.text)
elif args.group:
    resp = client.send_message(group_id=args.group, text=args.text)
else:
    print('ERROR: --recipient or --group required', file=sys.stderr)
    sys.exit(2)

print(f'Status: {resp.status_code}, success={resp.success}, message_id={resp.message_id}')
sys.exit(0 if resp.success else 1)
