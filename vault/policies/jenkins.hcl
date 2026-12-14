# Jenkins may only read these secrets, nothing else
path "secret/data/vayusense/dockerhub" {
  capabilities = ["read"]
}

# Login of the retrain-bot Jenkins user, used by the retrain CronJob
path "secret/data/vayusense/jenkins-trigger" {
  capabilities = ["read"]
}

# Gmail login for the build emails (Jenkins credential gmail-smtp)
path "secret/data/vayusense/gmail" {
  capabilities = ["read"]
}

# Shared secret that GitHub signs webhooks with (Jenkins credential github-webhook-secret)
path "secret/data/vayusense/github-webhook" {
  capabilities = ["read"]
}

# GitHub token for the GitHub server setting (Jenkins credential github-pat-secret)
path "secret/data/vayusense/github-pat" {
  capabilities = ["read"]
}
