# Jenkins may only read the Docker Hub login, nothing else
path "secret/data/vayusense/dockerhub" {
  capabilities = ["read"]
}
