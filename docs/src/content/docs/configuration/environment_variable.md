---
title: Environment variables
sidebar:
  label: "[lucide:dollar-sign] Environment variables"
  order: 1
---
## API 

In addition to the configuration file (see the [configuration file documentation](/configuration/configuration_file/)), you can set the following environment variables:

| Variable | Type | Default | Description |
| --- | --- | --- | --- |
| CONFIG_FILE | str | `"config.yml"` | Path to the configuration file. |
| GUNICORN_CMD_ARGS | str | `""` | Additional gunicorn command arguments (ex. `--log-config app/log.conf`). |
| PROMETHEUS_MULTIPROC_DIR | str | | Directory to store Prometheus multiprocessing files. When set, `/metrics` aggregates the metrics of every worker; when unset, it serves those of the process that answers. The API image sets it to `/tmp/prometheus_multiproc`. |

## Playground

For adapt the playground docker image for your deployment, you can build it with the following arguments. For more information, consult the [reflex self-hosting documentation](https://reflex.dev/docs/hosting/self-hosting/).

| Argument | Type | Default | Description |
| --- | --- | --- | --- |
| CONFIG_FILE | str | `"config.example.yml"` | Path to your configuration file. |
| REFLEX_BACKEND_URL | str | `"http://localhost:8500"` | URL of the backend API. |
| REFLEX_FRONTEND_URL | str | `"http://localhost:8501"` | URL of the frontend application. |
| REFLEX_FRONTEND_PATH | str | `""` | Path of the frontend application. |
| REFLEX_TRANSPORT | str | `"websocket"` | Transport between the Playground frontend and backend. Set `polling` when the infrastructure blocks WebSocket upgrades: the Playground then uses Socket.IO HTTP long-polling and runs a single worker. |
| FAVICON | str | `"./playground/assets/logo.svg"` | Path to your favicon file. |
| BUILD_PLACEHOLDER_VARIABLES | str | `""` | Space-separated `NAME=value` pairs, for the variables of the configuration file that are only available at run time. The build resolves the variables of the fields the frontend reads, and fails when one of them is missing: the `playground_*` fields and `dependencies.redis.url`. The SSO fields only the container entrypoint reads, such as `auth_sso_client_secret` and `auth_playground_url`, are resolved when the container starts and need no placeholder. Give a placeholder, never the real value: it stays in the image history. |

Example: 
```bash
 docker build --build-arg \
 CONFIG_FILE=config.yml \
 FAVICON=./playground/assets/logo.svg \
 --file playground/Dockerfile --tag playground:latest .
```