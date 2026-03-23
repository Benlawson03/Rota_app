"""FastAPI application entry point."""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.database import create_tables
from app.routers.auth_router import router as auth_router
from app.routers.availability_router import router as availability_router
from app.routers.rota_router import router as rota_router
from app.routers.staff_router import router as staff_router

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Starting up — creating database tables...")
    create_tables()
    logger.info("Database ready.")
    yield
    logger.info("Shutting down.")


app = FastAPI(
    title="Spa Rota Scheduler",
    description=(
        "Automated rota scheduling for a spa/leisure centre. "
        "Generates weekly rotas using CP-SAT constraint optimisation."
    ),
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Tighten in production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router)
app.include_router(staff_router)
app.include_router(availability_router)
app.include_router(rota_router)


@app.get("/health")
async def health():
    return {"status": "ok", "service": "spa-rota-scheduler"}


@app.get("/")
async def root():
    return {
        "message": "Spa Rota Scheduler API",
        "docs": "/docs",
        "health": "/health",
    }
