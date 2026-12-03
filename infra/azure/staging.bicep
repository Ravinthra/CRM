@description('Azure region for all deployment resources (default Central India; verify B1ms/VM/OpenAI quota first).')
param location string = resourceGroup().location

@description('Short environment prefix (lowercase alphanumeric, e.g. crmstg or crmprod).')
@minLength(3)
@maxLength(16)
param environmentPrefix string = 'crmstg'

@allowed([
  'staging'
  'production'
])
@description('Target environment ring mapped to DJANGO_SETTINGS_MODULE config.settings.<env>.')
param deployEnvironment string = 'staging'

@description('Allowed HTTPS web origin for CORS, CSRF, and WebAuthn passkey RP origin verification.')
param stagingWebOrigin string

@description('Public hostname or FQDN matching HTTPS TLS certificate and WEBAUTHN_RP_ID.')
param allowedHostName string = 'crm-staging.example.invalid'

@description('Linux VM admin username (SSH key authentication only).')
param adminUsername string = 'crmops'

@description('SSH public key injected into the 8 GB Azure Linux host.')
param adminSshPublicKey string

@description('Trusted management CIDR permitted on SSH port 22 (never use 0.0.0.0/0 in live env).')
param adminSshSourceCidr string = '127.0.0.1/32'

@allowed([
  'Standard_B2ms'
  'Standard_D2s_v3'
  'Standard_D2s_v5'
])
@description('Azure Linux server VM size targeting 8 GB RAM for Django, React/Nginx, Judge0, cron & Superset.')
param vmSize string = 'Standard_B2ms'

@description('PostgreSQL Flexible Server admin username (super/admin provisioning account).')
param postgresAdminLogin string = 'crm_admin'

@secure()
@description('Strong PostgreSQL admin password (stored in Key Vault / passed at deploy only).')
param postgresAdminPassword string

@description('PostgreSQL Flexible Server SKU per updated brief (Burstable B1MS). Validate regional quota before deploy.')
param postgresSkuName string = 'Standard_B1ms'

@description('PostgreSQL Flexible Server storage in GB (32 GB per updated brief).')
@minValue(32)
@maxValue(16384)
param postgresStorageGb int = 32

@allowed([
  '16'
  '15'
])
@description('PostgreSQL engine major version.')
param postgresVersion string = '16'

@description('Enable pg_cron extension allowlist on Azure PostgreSQL (Linux VM cron always runs /jobs/* safely too).')
param enablePgCron bool = false

@description('Provision Azure OpenAI and Azure Speech Cognitive Services resources (set false until quota approved).')
param deployCognitiveServices bool = false

@description('Optional pre-existing Azure OpenAI endpoint when deployCognitiveServices=false.')
param azureOpenAiEndpoint string = ''

@secure()
@description('Optional pre-existing Azure OpenAI API key.')
param azureOpenAiApiKey string = ''

@secure()
@description('Optional pre-existing Azure Speech subscription key.')
param azureSpeechKey string = ''

@secure()
@description('Django SECRET_KEY (>=32 random chars).')
param djangoSecretKey string

@secure()
@description('Base64 32-byte Fernet encryption key for PII fields.')
param fieldEncryptionKey string

@secure()
@description('Random HMAC-SHA256 secret for setup codes and blind lookup indexes (no OTPs ever sent).')
param hmacHashSecret string

@secure()
@description('Strong random X-CRM-Job-Secret (>=32 chars) protecting /jobs/* cron endpoints.')
param crmJobSecret string

@secure()
@description('Judge0 internal authentication token (isolated on internal Docker network).')
param judge0AuthToken string

@secure()
@description('Apache Superset FLASK SECRET_KEY (>=32 random chars).')
param supersetSecretKey string

var envShort = toLower(environmentPrefix)
var suffixHash = take(uniqueString(resourceGroup().id), 6)
var pgServerName = '${envShort}-pg-${suffixHash}'
var vmName = '${envShort}-linux-app'
var kvName = take('${envShort}-kv-${suffixHash}', 24)
var storageName = take(toLower('${envShort}st${suffixHash}'), 24)
var openAiName = '${envShort}-openai-${suffixHash}'
var speechName = '${envShort}-speech-${suffixHash}'

// Cloud-init script (zero secrets embedded): installs Docker Engine + Compose plugin, firewall, and /opt/crm paths.
var cloudInitTemplate = '''#cloud-config
package_update: true
packages:
  - ca-certificates
  - curl
  - gnupg
  - postgresql-client-16
  - cron
  - ufw
runcmd:
  - mkdir -p /opt/crm /var/log/crm /etc/letsencrypt
  - install -m 0755 -d /etc/apt/keyrings
  - curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
  - chmod a+r /etc/apt/keyrings/docker.asc
  - echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo "$VERSION_CODENAME") stable" > /etc/apt/sources.list.d/docker.list
  - apt-get update && apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
  - usermod -aG docker __ADMIN_USER__
  - ufw default deny incoming
  - ufw default allow outgoing
  - ufw allow 22/tcp
  - ufw allow 80/tcp
  - ufw allow 443/tcp
  - ufw --force enable
'''
var cloudInitScript = replace(cloudInitTemplate, '__ADMIN_USER__', adminUsername)

@description('Managed identity for Key Vault secret access, Azure Blob RBAC, and telemetry.')
resource appIdentity 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: '${envShort}-identity'
  location: location
}

resource logAnalytics 'Microsoft.OperationalInsights/workspaces@2023-09-01' = {
  name: '${envShort}-logs'
  location: location
  properties: {
    sku: {
      name: 'PerGB2018'
    }
    retentionInDays: 30
  }
}

resource appInsights 'Microsoft.Insights/components@2020-02-02' = {
  name: '${envShort}-insights'
  location: location
  kind: 'web'
  properties: {
    Application_Type: 'web'
    WorkspaceResourceId: logAnalytics.id
  }
}

resource keyVault 'Microsoft.KeyVault/vaults@2023-07-01' = {
  name: kvName
  location: location
  properties: {
    tenantId: subscription().tenantId
    sku: {
      family: 'A'
      name: 'standard'
    }
    enableRbacAuthorization: true
    enableSoftDelete: true
    softDeleteRetentionInDays: 7
    enablePurgeProtection: true
  }
}

resource kvSecretsUserRole 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: keyVault
  name: guid(keyVault.id, appIdentity.id, 'KeyVaultSecretsUser')
  properties: {
    roleDefinitionId: subscriptionResourceId(
      'Microsoft.Authorization/roleDefinitions',
      '4633458b-17de-408a-b874-0445c86b69e6'
    )
    principalId: appIdentity.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

// Store core runtime secrets cleanly inside Key Vault at deployment time.
resource kvSecretDjango 'Microsoft.KeyVault/vaults/secrets@2023-07-01' = {
  parent: keyVault
  name: 'django-secret-key'
  properties: {
    value: djangoSecretKey
  }
}

resource kvSecretFernet 'Microsoft.KeyVault/vaults/secrets@2023-07-01' = {
  parent: keyVault
  name: 'field-encryption-key'
  properties: {
    value: fieldEncryptionKey
  }
}

resource kvSecretHmac 'Microsoft.KeyVault/vaults/secrets@2023-07-01' = {
  parent: keyVault
  name: 'hmac-hash-secret'
  properties: {
    value: hmacHashSecret
  }
}

resource kvSecretJob 'Microsoft.KeyVault/vaults/secrets@2023-07-01' = {
  parent: keyVault
  name: 'crm-job-secret'
  properties: {
    value: crmJobSecret
  }
}

resource kvSecretPgAdmin 'Microsoft.KeyVault/vaults/secrets@2023-07-01' = {
  parent: keyVault
  name: 'postgres-admin-password'
  properties: {
    value: postgresAdminPassword
  }
}

resource kvSecretJudge0 'Microsoft.KeyVault/vaults/secrets@2023-07-01' = {
  parent: keyVault
  name: 'judge0-auth-token'
  properties: {
    value: judge0AuthToken
  }
}

resource kvSecretSuperset 'Microsoft.KeyVault/vaults/secrets@2023-07-01' = {
  parent: keyVault
  name: 'superset-secret-key'
  properties: {
    value: supersetSecretKey
  }
}

resource kvSecretAzureOpenAi 'Microsoft.KeyVault/vaults/secrets@2023-07-01' = if (!empty(azureOpenAiApiKey)) {
  parent: keyVault
  name: 'azure-openai-api-key'
  properties: {
    value: azureOpenAiApiKey
  }
}

resource kvSecretAzureSpeech 'Microsoft.KeyVault/vaults/secrets@2023-07-01' = if (!empty(azureSpeechKey)) {
  parent: keyVault
  name: 'azure-speech-key'
  properties: {
    value: azureSpeechKey
  }
}

// Private Azure Blob Storage container (replaces development Cloudinary behind file_service)
resource storageAccount 'Microsoft.Storage/storageAccounts@2023-05-01' = {
  name: storageName
  location: location
  sku: {
    name: 'Standard_LRS'
  }
  kind: 'StorageV2'
  properties: {
    allowBlobPublicAccess: false
    minimumTlsVersion: 'TLS1_2'
    supportsHttpsTrafficOnly: true
  }
}

resource blobService 'Microsoft.Storage/storageAccounts/blobServices@2023-05-01' = {
  parent: storageAccount
  name: 'default'
}

resource privateAssetsContainer 'Microsoft.Storage/storageAccounts/blobServices/containers@2023-05-01' = {
  parent: blobService
  name: 'crm-private-assets'
  properties: {
    publicAccess: 'None'
  }
}

resource blobContributorRole 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: storageAccount
  name: guid(storageAccount.id, appIdentity.id, 'StorageBlobDataContributor')
  properties: {
    roleDefinitionId: subscriptionResourceId(
      'Microsoft.Authorization/roleDefinitions',
      'ba92f5b4-2d11-453d-a403-e96b0029c9fe'
    )
    principalId: appIdentity.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

// Azure Database for PostgreSQL Flexible Server (Burstable B1MS, 32 GB per updated brief)
resource postgresServer 'Microsoft.DBforPostgreSQL/flexibleServers@2024-08-01' = {
  name: pgServerName
  location: location
  sku: {
    name: postgresSkuName
    tier: 'Burstable'
  }
  properties: {
    administratorLogin: postgresAdminLogin
    administratorLoginPassword: postgresAdminPassword
    version: postgresVersion
    storage: {
      storageSizeGB: postgresStorageGb
      autoGrow: 'Enabled'
    }
    backup: {
      backupRetentionDays: 7
      geoRedundantBackup: 'Disabled'
    }
    highAvailability: {
      mode: 'Disabled'
    }
  }
}

resource postgresDb 'Microsoft.DBforPostgreSQL/flexibleServers/databases@2024-08-01' = {
  parent: postgresServer
  name: 'crm_db'
  properties: {
    charset: 'UTF8'
    collation: 'en_US.utf8'
  }
}

resource pgRequireSslConfig 'Microsoft.DBforPostgreSQL/flexibleServers/configurations@2024-08-01' = {
  parent: postgresServer
  name: 'require_secure_transport'
  properties: {
    value: 'ON'
    source: 'user-override'
  }
}

resource pgCronExtensionsConfig 'Microsoft.DBforPostgreSQL/flexibleServers/configurations@2024-08-01' = if (enablePgCron) {
  parent: postgresServer
  name: 'azure.extensions'
  properties: {
    value: 'PG_CRON'
    source: 'user-override'
  }
}

// Restrict PostgreSQL network access strictly to the Linux VM static public IP (never 0.0.0.0/0).
resource pgVmFirewallRule 'Microsoft.DBforPostgreSQL/flexibleServers/firewallRules@2024-08-01' = {
  parent: postgresServer
  name: 'allow-app-linux-vm'
  properties: {
    startIpAddress: vmPublicIp.properties.ipAddress
    endIpAddress: vmPublicIp.properties.ipAddress
  }
}

// Optional Azure OpenAI & Azure Speech Cognitive Services resources (production ai_service providers)
resource azureOpenAiAccount 'Microsoft.CognitiveServices/accounts@2024-10-01' = if (deployCognitiveServices) {
  name: openAiName
  location: location
  kind: 'OpenAI'
  sku: {
    name: 'S0'
  }
  properties: {
    customSubDomainName: openAiName
    publicNetworkAccess: 'Enabled'
  }
}

resource azureSpeechAccount 'Microsoft.CognitiveServices/accounts@2024-10-01' = if (deployCognitiveServices) {
  name: speechName
  location: location
  kind: 'SpeechServices'
  sku: {
    name: 'S0'
  }
  properties: {
    customSubDomainName: speechName
    publicNetworkAccess: 'Enabled'
  }
}

// Virtual Network, NSG & 8 GB RAM Azure Linux Server hosting React, Django, Judge0, cron & Superset
resource vnet 'Microsoft.Network/virtualNetworks@2024-01-01' = {
  name: '${envShort}-vnet'
  location: location
  properties: {
    addressSpace: {
      addressPrefixes: [
        '10.20.0.0/16'
      ]
    }
    subnets: [
      {
        name: 'app-subnet'
        properties: {
          addressPrefix: '10.20.1.0/24'
          networkSecurityGroup: {
            id: nsg.id
          }
        }
      }
    ]
  }
}

resource nsg 'Microsoft.Network/networkSecurityGroups@2024-01-01' = {
  name: '${envShort}-nsg'
  location: location
  properties: {
    securityRules: [
      {
        name: 'AllowHttpsInbound'
        properties: {
          priority: 100
          protocol: 'Tcp'
          access: 'Allow'
          direction: 'Inbound'
          sourceAddressPrefix: '*'
          sourcePortRange: '*'
          destinationAddressPrefix: '*'
          destinationPortRange: '443'
        }
      }
      {
        name: 'AllowHttpAcmeRedirect'
        properties: {
          priority: 110
          protocol: 'Tcp'
          access: 'Allow'
          direction: 'Inbound'
          sourceAddressPrefix: '*'
          sourcePortRange: '*'
          destinationAddressPrefix: '*'
          destinationPortRange: '80'
        }
      }
      {
        name: 'AllowRestrictedSsh'
        properties: {
          priority: 120
          protocol: 'Tcp'
          access: 'Allow'
          direction: 'Inbound'
          sourceAddressPrefix: adminSshSourceCidr
          sourcePortRange: '*'
          destinationAddressPrefix: '*'
          destinationPortRange: '22'
        }
      }
    ]
  }
}

resource vmPublicIp 'Microsoft.Network/publicIPAddresses@2024-01-01' = {
  name: '${envShort}-pip'
  location: location
  sku: {
    name: 'Standard'
  }
  properties: {
    publicIPAllocationMethod: 'Static'
    dnsSettings: {
      domainNameLabel: '${envShort}-${uniqueString(resourceGroup().id)}'
    }
  }
}

resource vmNic 'Microsoft.Network/networkInterfaces@2024-01-01' = {
  name: '${envShort}-nic'
  location: location
  properties: {
    ipConfigurations: [
      {
        name: 'ipconfig1'
        properties: {
          privateIPAllocationMethod: 'Dynamic'
          publicIPAddress: {
            id: vmPublicIp.id
          }
          subnet: {
            id: '${vnet.id}/subnets/app-subnet'
          }
        }
      }
    ]
  }
}

resource linuxVm 'Microsoft.Compute/virtualMachines@2024-07-01' = {
  name: vmName
  location: location
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: {
      '${appIdentity.id}': {}
    }
  }
  properties: {
    hardwareProfile: {
      vmSize: vmSize
    }
    osProfile: {
      computerName: vmName
      adminUsername: adminUsername
      customData: base64(cloudInitScript)
      linuxConfiguration: {
        disablePasswordAuthentication: true
        ssh: {
          publicKeys: [
            {
              path: '/home/${adminUsername}/.ssh/authorized_keys'
              keyData: adminSshPublicKey
            }
          ]
        }
      }
    }
    storageProfile: {
      imageReference: {
        publisher: 'Canonical'
        offer: 'ubuntu-24_04-lts'
        sku: 'server'
        version: 'latest'
      }
      osDisk: {
        createOption: 'FromImage'
        diskSizeGB: 64
        managedDisk: {
          storageAccountType: 'StandardSSD_LRS'
        }
      }
    }
    networkProfile: {
      networkInterfaces: [
        {
          id: vmNic.id
        }
      ]
    }
    tags: {
      Environment: deployEnvironment
      Application: 'RecruitmentStaffingCRM'
      TargetHostSpec: 'AzureLinux8GB'
    }
  }
}

output vmPublicIp string = vmPublicIp.properties.ipAddress
output vmFqdn string = vmPublicIp.properties.dnsSettings.fqdn
output webOriginConfigured string = stagingWebOrigin
output allowedHostConfigured string = allowedHostName
output postgresHostFqdn string = postgresServer.properties.fullyQualifiedDomainName
output postgresDatabaseName string = postgresDb.name
output keyVaultName string = keyVault.name
output storageAccountName string = storageAccount.name
output appInsightsName string = appInsights.name
output azureOpenAiEndpointResolved string = deployCognitiveServices ? azureOpenAiAccount.properties.endpoint : azureOpenAiEndpoint
output managedIdentityPrincipalId string = appIdentity.properties.principalId
