from fastapi import FastAPI

from querypilot.config import Settings

app = FastAPI(title=Settings().app_name)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
