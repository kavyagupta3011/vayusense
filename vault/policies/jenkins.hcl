# Jenkins may only read these secrets, nothing else
path "secret/data/vayusense/dockerhub" {
  capabilities = ["read"]
}

# Login of the retrain-bot Jenkins user, used by the retrain CronJob
path "secret/data/vayusense/jenkins-trigger" {
  capabilities = ["read"]
}

# Password of the Filebeat writer user, put into a Kubernetes Secret by Ansible
path "secret/data/vayusense/filebeat" {
  capabilities = ["read"]
}
