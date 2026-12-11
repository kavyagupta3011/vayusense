# Vault server settings
storage "file" {
  path = "/vault/file"
}

# No TLS because the port is only open on 127.0.0.1 (see docker-compose.yml)
listener "tcp" {
  address     = "0.0.0.0:8200"
  tls_disable = true
}

api_addr      = "http://127.0.0.1:8200"
ui            = true
disable_mlock = true
