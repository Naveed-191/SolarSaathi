# SolarSaathi — Naveed's module

This module implements the solar_data MCP server and provides tools for the
solar-weather-agent in Microsoft Foundry. The server runs in FastAPI using the
official MCP Python SDK's FastMCP. Open-Meteo supplies external data.

## Files

- main.py — get_sun_hours(city), get_weather(city, survey_date), HTTP MCP endpoint
- requirements.txt — Python dependencies
- Dockerfile — Azure Container Apps container

## Run locally (PowerShell)

Install Python 3.12, open PowerShell in this folder, then run each line.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:SOLAR_MCP_KEY = [guid]::NewGuid().ToString("N")
.\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000/health in your browser. The MCP endpoint is
http://127.0.0.1:8000/mcp. MCP needs an MCP client and the x-solar-key header.
Foundry cannot access your localhost.

## Deploy to Azure

Install Azure CLI and sign in with an account that can create resources in the
subscription. Container Apps and its image registry can incur costs. Use your
team's approved subscription and region. The commands below create resources.
Run from this folder in PowerShell. Change the example names or region if needed.

```powershell
az login
az account show
$rg = "rg-solarsaathi-naveed"
$appName = "solar-data-naveed"
$region = "westeurope"
az group create --name $rg --location $region
az containerapp up --name $appName --resource-group $rg --location $region --source . --ingress external --target-port 8000
```

Set the key as a Container Apps secret. The endpoint rejects requests until
the key is configured. Keep the generated value in a secure location for Foundry.

```powershell
$solarKey = [guid]::NewGuid().ToString("N")
az containerapp secret set --name $appName --resource-group $rg --secrets "solar-mcp-key=$solarKey"
az containerapp update --name $appName --resource-group $rg --set-env-vars "SOLAR_MCP_KEY=secretref:solar-mcp-key"
$fqdn = az containerapp show --name $appName --resource-group $rg --query properties.configuration.ingress.fqdn -o tsv
"https://$fqdn/mcp"
```

Do not commit the key or put it in screenshots. For an organization deployment,
use your team's approved identity and network configuration. Delete only the
dedicated demo resource group when your team no longer needs it, after reviewing
its contents.

## Connect the Foundry agent

1. Open your team's Foundry project and create an agent named
   `solar-weather-agent`.
2. In Tools / Add tool, select a custom MCP server. Enter the deployed HTTPS
   URL ending in /mcp. Use server label `solar_data` if requested.
3. Configure the request header `x-solar-key` with the secret value through
   the supported credential configuration in your Foundry version. If custom
   headers are unavailable, configure supported authentication with your team
   before connecting.
4. Allow get_sun_hours and get_weather. Approve tool calls if the portal asks.
5. Add the instructions below and save.

### Agent instructions

You are SolarSaathi's solar data assistant. Use get_sun_hours for a city's
estimated peak sun hours and get_weather for a survey date forecast. Ask for
the city and date when missing. State the source and explain that recent
peak sun hours are estimates. If a date is outside the forecast range or a
tool fails, explain the limitation. Never invent weather or radiation values.

### Demo prompts and expected results

1. What are the estimated peak sun hours in Lahore?
   Expect a get_sun_hours call, a numeric estimate and the source.
2. What is the weather in Lahore tomorrow for a solar survey?
   Expect a get_weather call for the resolved date and forecast details.
3. What is the weather for my survey?
   Expect a question asking for the city and date.

## Data notes

Peak sun hours here are estimated from the mean of up to 30 recent daily
shortwave radiation sums, divided by 3.6 MJ per kWh. This is a horizontal
radiation estimate, and does not include roof angle, shading, or annual
variation. It is distinct from daylight duration. Weather forecasts have a
limited horizon, and city matching uses the first geocoding result. Add country
or coordinates if your team needs unambiguous locations.

References

- https://open-meteo.com/en/docs
- https://open-meteo.com/en/docs/geocoding-api
- https://learn.microsoft.com/en-us/azure/foundry/agents/how-to/tools/model-context-protocol
- https://learn.microsoft.com/en-us/azure/container-apps/get-started


## Local demo and optional Studio UI

After installing requirements, run `python local_demo.py` for an interactive MCP client. It starts a temporary loopback server and uses an ephemeral key. City lookups require internet access.

For the separate Studio interface, install `requirements-ui.txt`, set `SOLAR_PROJECT_ENDPOINT` to your Foundry project endpoint and sign in with Azure CLI. Configure the solar-weather-agent as described above. Run `python -m uvicorn web_ui:app --host 127.0.0.1 --port 8080` and open http://127.0.0.1:8080. Keep it local. To require a login set SOLAR_REQUIRE_AUTH=1 and provide SOLAR_UI_PASSWORD for the solar user.
