# Vault

Vault keeps the Docker Hub login for VayuSense. Jenkins reads it with an AppRole
that can only read the secrets listed below (see `policies/jenkins.hcl`).

## Everyday use

```bash
docker compose -f vault/docker-compose.yml up -d   # start (it also starts with Docker)
docker exec vault vault status                     # Sealed: true after a restart
docker exec -it vault vault operator unseal        # paste the unseal key
```

The unseal key and root token are never stored in this repo.

## What is stored

| Path | Keys | Who can read |
|------|------|--------------|
| `secret/vayusense/dockerhub` | `username`, `token` | root, `jenkins` policy |
| `secret/vayusense/jenkins-trigger` | `user`, `token` | root, `jenkins` policy |
| `secret/vayusense/elk` | `elastic_password`, `kibana_password` | root only |
| `secret/vayusense/filebeat` | `password` | root, `jenkins` policy |

## Jenkins login (AppRole)

- Role: `jenkins`, policy `jenkins` (see `policies/jenkins.hcl`), token lives 20 minutes
- Jenkins credentials: `vault-role-id` and `vault-secret-id` (Secret text)

## Root token

The root token is kept outside the repo (in `~/vault-keys.txt`, mode 600), next to the unseal key.
Do not revoke it: since Vault 2.0, `operator generate-root` also needs a valid token,
so revoking the only root token locks admin access out for good.

```bash
docker exec -it vault vault login        # paste the root token, then run admin commands
docker exec vault sh -c 'rm -f ~/.vault-token'   # log the CLI out again when finished
```
