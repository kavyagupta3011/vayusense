# Jenkins may only read these two secrets, nothing else
path "secret/data/vayusense/dockerhub" {
  capabilities = ["read"]
}

# Login of the retrain-bot Jenkins user, used by the retrain CronJob
path "secret/data/vayusense/jenkins-trigger" {
  capabilities = ["read"]
}
