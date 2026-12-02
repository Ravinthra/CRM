@description('Azure region for all staging resources (default Central India per compliance baseline).')
param location string = resourceGroup().location

@description('Short environment prefix (e.g. crm-stg).')
@minLength(3)
@maxLength(16)
param environmentPrefix string = 'crmstg'

@description('Container Registry login server (e.g. crmstgacr.azurecr.io).')
param containerRegistryServer string

@description('API Docker image tag.')
param backendImageTag string = 'latest'

@description('Frontend Docker image tag.')
param frontendImageTag string = 'latest'

@description('Allowed web origin for staging CORS/CSRF (HTTPS).')
param stagingWebOrigin string

@secure()
@description('Strong MySQL admin password (stored in Key Vault / passed at deployment only).')
param mysqlAdminPassword string

@secure()
@description('Django SECRET_KEY (>=32 random chars).')
param djangoSecretKey string

@secure()
@description('Base64 32-byte Fernet encryption key for PII fields.')
param fieldEncryptionKey string

@secure()
@description('Random HMAC secret for OTP hashing.')
param otpHashSecret string

@secure()
@description('Judge0 shared authentication token.')
param judge0AuthToken string

@description('Managed identity for Key Vault secret access and ACR pull.')
resource appIdentity 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: '${environmentPrefix}-identity'
  location: location
}

resource logAnalytics 'Microsoft.OperationalInsights/workspaces@2023-09-01' = {
  name: '${environmentPrefix}-logs'
  location: location
  properties: {
    sku: {
      name: 'PerGB2018'
    }
    retentionInDays: 30
  }
}

resource appInsights 'Microsoft.Insights/components@2020-02-02' = {
  name: '${environmentPrefix}-insights'
  location: location
  kind: 'web'
  properties: {
    Application_Type: 'web'
    WorkspaceResourceId: logAnalytics.id
  }
}

resource keyVault 'Microsoft.KeyVault/vaults@2023-07-01' = {
  name: '${environmentPrefix}-kv'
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

resource storageAccount 'Microsoft.Storage/storageAccounts@2023-05-01' = {
  name: toLower('${environmentPrefix}assets')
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

resource mysqlServer 'Microsoft.DBforMySQL/flexibleServers@2023-12-30' = {
  name: '${environmentPrefix}-mysql'
  location: location
  sku: {
    name: 'Standard_B2s'
    tier: 'Burstable'
  }
  properties: {
    administratorLogin: 'crm_admin'
    administratorLoginPassword: mysqlAdminPassword
    version: '8.0.21'
    storage: {
      storageSizeGB: 32
      autoGrow: 'Enabled'
    }
    backup: {
      backupRetentionDays: 7
      geoRedundantBackup: 'Disabled'
    }
  }
}

resource mysqlDb 'Microsoft.DBforMySQL/flexibleServers/databases@2023-12-30' = {
  parent: mysqlServer
  name: 'crm_db'
  properties: {
    charset: 'utf8mb4'
    collation: 'utf8mb4_unicode_ci'
  }
}

resource redisCache 'Microsoft.Cache/redis@2024-03-01' = {
  name: '${environmentPrefix}-redis'
  location: location
  properties: {
    sku: {
      name: 'Basic'
      family: 'C'
      capacity: 0
    }
    enableNonSslPort: false
    minimumTlsVersion: '1.2'
  }
}

resource containerAppsEnv 'Microsoft.App/managedEnvironments@2024-03-01' = {
  name: '${environmentPrefix}-cae'
  location: location
  properties: {
    appLogsConfiguration: {
      destination: 'log-analytics'
      logAnalyticsConfiguration: {
        customerId: logAnalytics.properties.customerId
        sharedKey: logAnalytics.listKeys().primarySharedKey
      }
    }
  }
}

// Isolated Judge0 Sandbox Container App (internal-only ingress; unreachable from public internet)
resource judge0App 'Microsoft.App/containerApps@2024-03-01' = {
  name: '${environmentPrefix}-judge0'
  location: location
  properties: {
    managedEnvironmentId: containerAppsEnv.id
    configuration: {
      ingress: {
        external: false
        targetPort: 2358
        transport: 'http'
      }
      secrets: [
        {
          name: 'judge0-auth-token'
          value: judge0AuthToken
        }
      ]
    }
    template: {
      containers: [
        {
          name: 'judge0'
          image: 'judge0/judge0:latest'
          resources: {
            cpu: json('1.0')
            memory: '2Gi'
          }
          env: [
            {
              name: 'AUTHN_TOKEN'
              secretRef: 'judge0-auth-token'
            }
          ]
        }
      ]
      scale: {
        minReplicas: 1
        maxReplicas: 2
      }
    }
  }
}

resource apiApp 'Microsoft.App/containerApps@2024-03-01' = {
  name: '${environmentPrefix}-api'
  location: location
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: {
      '${appIdentity.id}': {}
    }
  }
  properties: {
    managedEnvironmentId: containerAppsEnv.id
    configuration: {
      ingress: {
        external: true
        targetPort: 8000
        transport: 'http'
        allowInsecure: false
      }
      secrets: [
        {
          name: 'django-secret-key'
          value: djangoSecretKey
        }
        {
          name: 'field-encryption-key'
          value: fieldEncryptionKey
        }
        {
          name: 'otp-hash-secret'
          value: otpHashSecret
        }
        {
          name: 'db-password'
          value: mysqlAdminPassword
        }
        {
          name: 'judge0-auth-token'
          value: judge0AuthToken
        }
      ]
    }
    template: {
      containers: [
        {
          name: 'api'
          image: '${containerRegistryServer}/crm-backend:${backendImageTag}'
          resources: {
            cpu: json('1.0')
            memory: '2Gi'
          }
          env: [
            {
              name: 'DJANGO_SETTINGS_MODULE'
              value: 'config.settings.staging'
            }
            {
              name: 'DJANGO_SECRET_KEY'
              secretRef: 'django-secret-key'
            }
            {
              name: 'FIELD_ENCRYPTION_KEY'
              secretRef: 'field-encryption-key'
            }
            {
              name: 'OTP_HASH_SECRET'
              secretRef: 'otp-hash-secret'
            }
            {
              name: 'DB_HOST'
              value: mysqlServer.properties.fullyQualifiedDomainName
            }
            {
              name: 'DB_NAME'
              value: 'crm_db'
            }
            {
              name: 'DB_USER'
              value: 'crm_admin'
            }
            {
              name: 'DB_PASSWORD'
              secretRef: 'db-password'
            }
            {
              name: 'CORS_ALLOWED_ORIGINS'
              value: stagingWebOrigin
            }
            {
              name: 'CSRF_TRUSTED_ORIGINS'
              value: stagingWebOrigin
            }
            {
              name: 'AZURE_KEY_VAULT_NAME'
              value: keyVault.name
            }
            {
              name: 'AZURE_STORAGE_ACCOUNT_NAME'
              value: storageAccount.name
            }
            {
              name: 'JUDGE0_API_URL'
              value: 'http://${judge0App.properties.configuration.ingress.fqdn}'
            }
            {
              name: 'JUDGE0_AUTH_TOKEN'
              secretRef: 'judge0-auth-token'
            }
            {
              name: 'APPLICATIONINSIGHTS_CONNECTION_STRING'
              value: appInsights.properties.ConnectionString
            }
          ]
        }
      ]
      scale: {
        minReplicas: 1
        maxReplicas: 3
      }
    }
  }
}

resource celeryWorkerApp 'Microsoft.App/containerApps@2024-03-01' = {
  name: '${environmentPrefix}-worker'
  location: location
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: {
      '${appIdentity.id}': {}
    }
  }
  properties: {
    managedEnvironmentId: containerAppsEnv.id
    configuration: {
      secrets: [
        {
          name: 'django-secret-key'
          value: djangoSecretKey
        }
        {
          name: 'field-encryption-key'
          value: fieldEncryptionKey
        }
        {
          name: 'otp-hash-secret'
          value: otpHashSecret
        }
        {
          name: 'db-password'
          value: mysqlAdminPassword
        }
      ]
    }
    template: {
      containers: [
        {
          name: 'celery-worker'
          image: '${containerRegistryServer}/crm-backend:${backendImageTag}'
          command: ['celery', '-A', 'config', 'worker', '--loglevel=info']
          resources: {
            cpu: json('0.5')
            memory: '1Gi'
          }
          env: [
            {
              name: 'DJANGO_SETTINGS_MODULE'
              value: 'config.settings.staging'
            }
            {
              name: 'DJANGO_SECRET_KEY'
              secretRef: 'django-secret-key'
            }
            {
              name: 'FIELD_ENCRYPTION_KEY'
              secretRef: 'field-encryption-key'
            }
            {
              name: 'OTP_HASH_SECRET'
              secretRef: 'otp-hash-secret'
            }
            {
              name: 'DB_HOST'
              value: mysqlServer.properties.fullyQualifiedDomainName
            }
            {
              name: 'DB_NAME'
              value: 'crm_db'
            }
            {
              name: 'DB_USER'
              value: 'crm_admin'
            }
            {
              name: 'DB_PASSWORD'
              secretRef: 'db-password'
            }
          ]
        }
      ]
      scale: {
        minReplicas: 1
        maxReplicas: 2
      }
    }
  }
}

resource celeryBeatApp 'Microsoft.App/containerApps@2024-03-01' = {
  name: '${environmentPrefix}-beat'
  location: location
  properties: {
    managedEnvironmentId: containerAppsEnv.id
    configuration: {
      secrets: [
        {
          name: 'django-secret-key'
          value: djangoSecretKey
        }
        {
          name: 'field-encryption-key'
          value: fieldEncryptionKey
        }
        {
          name: 'otp-hash-secret'
          value: otpHashSecret
        }
        {
          name: 'db-password'
          value: mysqlAdminPassword
        }
      ]
    }
    template: {
      containers: [
        {
          name: 'celery-beat'
          image: '${containerRegistryServer}/crm-backend:${backendImageTag}'
          command: [
            'celery'
            '-A'
            'config'
            'beat'
            '--loglevel=info'
            '--scheduler'
            'django_celery_beat.schedulers:DatabaseScheduler'
          ]
          resources: {
            cpu: json('0.25')
            memory: '0.5Gi'
          }
          env: [
            {
              name: 'DJANGO_SETTINGS_MODULE'
              value: 'config.settings.staging'
            }
            {
              name: 'DJANGO_SECRET_KEY'
              secretRef: 'django-secret-key'
            }
            {
              name: 'FIELD_ENCRYPTION_KEY'
              secretRef: 'field-encryption-key'
            }
            {
              name: 'OTP_HASH_SECRET'
              secretRef: 'otp-hash-secret'
            }
            {
              name: 'DB_HOST'
              value: mysqlServer.properties.fullyQualifiedDomainName
            }
            {
              name: 'DB_NAME'
              value: 'crm_db'
            }
            {
              name: 'DB_USER'
              value: 'crm_admin'
            }
            {
              name: 'DB_PASSWORD'
              secretRef: 'db-password'
            }
          ]
        }
      ]
      scale: {
        minReplicas: 1
        maxReplicas: 1
      }
    }
  }
}

resource frontendApp 'Microsoft.App/containerApps@2024-03-01' = {
  name: '${environmentPrefix}-web'
  location: location
  properties: {
    managedEnvironmentId: containerAppsEnv.id
    configuration: {
      ingress: {
        external: true
        targetPort: 80
        transport: 'http'
        allowInsecure: false
      }
    }
    template: {
      containers: [
        {
          name: 'web'
          image: '${containerRegistryServer}/crm-frontend:${frontendImageTag}'
          resources: {
            cpu: json('0.5')
            memory: '1Gi'
          }
        }
      ]
      scale: {
        minReplicas: 1
        maxReplicas: 2
      }
    }
  }
}

output apiUrl string = 'https://${apiApp.properties.configuration.ingress.fqdn}'
output frontendUrl string = 'https://${frontendApp.properties.configuration.ingress.fqdn}'
output keyVaultName string = keyVault.name
output storageAccountName string = storageAccount.name
