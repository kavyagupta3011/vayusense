# Vault

Vault keeps the Docker Hub login for VayuSense. Jenkins reads it with an AppRole
that can only read `secret/vayusense/dockerhub`.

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

## Jenkins login (AppRole)

- Role: `jenkins`, policy `jenkins` (see `policies/jenkins.hcl`), token lives 20 minutes
- Jenkins credentials: `vault-role-id` and `vault-secret-id` (Secret text)

## Root token

The first root token was revoked after setup. When admin access is needed again,
make a new one with the unseal key, and revoke it when done:

```bash
docker exec -it vault vault operator generate-root -init     # prints a Nonce and an OTP
docker exec -it vault vault operator generate-root           # paste the unseal key; prints an Encoded Token
docker exec -it vault vault operator generate-root -decode=<Encoded Token> -otp=<OTP>
docker exec -it vault vault login                            # paste the new token
docker exec vault vault token revoke -self                   # when finished
```
