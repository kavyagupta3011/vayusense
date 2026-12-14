# The data download scripts in data_tools/ may only read the PurpleAir and OpenAQ keys
path "secret/data/vayusense/data-apis" {
  capabilities = ["read"]
}
