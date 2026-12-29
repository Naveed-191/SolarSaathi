# SolarSaathi ☀️

A solar planning assistant for households in Pakistan. It connects electricity usage, local sunlight and equipment prices to help a household compare solar systems and book a site survey.

**[Team application](app.py) · [Naveed’s MCP module](solar-mcp/) · [Database schema](api/schema.sql)**

![SolarSaathi home illustration](assets/hero_house.jpg)

## From a bill to a site survey

1. Enter monthly electricity consumption or estimate the load from appliances.
2. Look up local solar radiation and compare system types, equipment and estimated costs.
3. Explore installment options, generate a PDF quotation and check survey slots against the forecast.

## My contribution — solar data tools

I worked on connecting the assistant to solar and weather data with the Model Context Protocol. The tools use Open-Meteo. **Peak sun hours** express the energy equivalent of full sunlight, not the length of the day. Recent radiation is an estimate, and roof angle and shade can change actual yield.

| Tool | Example question |
| --- | --- |
| `get_sun_hours(city)` | How many peak sun hours does Lahore get? |
| `get_weather(city, survey_date)` | What weather is forecast for tomorrow’s survey in Multan? |

The team API mounts [its MCP tools](api/mcp_tools.py) at `/solar-mcp/mcp`. The [standalone server](solar-mcp/README.md) uses `/mcp`, requires an API key and includes a separate chat interface. Run them separately or use different ports.

## Run the team application

Use Python 3.12, PostgreSQL and a dedicated Microsoft Foundry development project. Run [schema.sql](api/schema.sql) once in an **empty** database. The product prices and policy values in this demo are examples.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Set `DATABASE_URL` to your PostgreSQL connection string. Set `PROJECT_ENDPOINT` and `AGENT_NAME` for an existing Foundry agent with a model and instructions. Sign in with Azure CLI for local development. Configure speech and document analysis separately if using those features.

Start the API and UI in separate terminals from the repository root.

```powershell
.\.venv\Scripts\python.exe -m uvicorn main:app --app-dir api --host 127.0.0.1 --port 8000
```

```powershell
.\.venv\Scripts\python.exe -m streamlit run app.py --server.address 127.0.0.1
```

Open [Streamlit](http://localhost:8501) and [API docs](http://localhost:8000/docs). For a local MCP demo without the team database, follow the [standalone guide](solar-mcp/README.md).

## Integration and privacy

The team app uses Streamlit, FastAPI, PostgreSQL and Microsoft Foundry. The API includes customer and booking operations. Use fictional records only. Keep the demo local until authentication and access controls are in place. A cloud agent cannot reach localhost. For remote tools, use a protected HTTPS endpoint and configure `PUBLIC_URL` accordingly.

Use an isolated Foundry agent because the session code creates and removes agent versions. The repository excludes credentials, customer records and deployment-specific endpoints. Keep secrets in local environment variables.
