#!/usr/bin/env bash
# Install Ansible for every user on this laptop (my user and jenkins).
# Usage (from the repo root): sudo bash ansible/install.sh
set -euo pipefail
cd "$(dirname "$0")"

python3 -m venv /opt/ansible/venv
/opt/ansible/venv/bin/pip install --upgrade pip
/opt/ansible/venv/bin/pip install --timeout 120 --retries 5 -r requirements.txt
/opt/ansible/venv/bin/ansible-galaxy collection install -r requirements.yml -p /opt/ansible/collections

# Everyone may read and run it; only root may change it
chmod -R a+rX /opt/ansible
ln -sf /opt/ansible/venv/bin/ansible /opt/ansible/venv/bin/ansible-playbook \
       /opt/ansible/venv/bin/ansible-galaxy /usr/local/bin/

ansible --version | head -1
