We will mostly use:

- DeepSeek V4.1 Flash 1017.

# Login

```bash
opencode auth login opencode
```

### Activar endpoints globals

```bash
# https://opencode.ai/console/org_01M93MQE15RSNJXAQC4RDGQAVF/settings/privacy#regions
# Set Regions >> Global
```

### DeepSeek API

```markdown
opencode run --model deepseek/deepseek-flash "Responde únicamente hola"
```

### DeepSeek Go Subscription

```markdown
opencode run --model opencode-go/deepseek-v4.1-flash "Responde únicamente hola"
```

# Cambiar modelo

```bash
nano ~/.config/opencode/opencode.json

# DeepSeek API key
{
  "$schema": "https://opencode.ai/config.json",
  "model": "deepseek/deepseek-flash"
}

# Subscription Go
{
  "$schema": "https://opencode.ai/config.json",
  "model": "opencode-go/deepseek-v4.1-flash"
}

# Subscription Go (ambas funcionan si el model está bien especificado)
opencode run --model opencode-go/deepseek-v4.1-flash "Responde únicamente hola"
opencode run "Responde únicamente hola"

# DeepSeek API Key
opencode run --model deepseek/deepseek-flash "Responde únicamente hola"

```