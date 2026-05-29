# uvicorn api:app --host 0.0.0.0 --port 8001  
import os
import tempfile
import shutil
from contextlib import asynccontextmanager

from fastapi import FastAPI, UploadFile, File, HTTPException
from pydantic import BaseModel
from fastapi.middleware.cors import CORSMiddleware

from test import DeepfakeDetector

MODEL_PATH = r".\checkpoints\best_model.pth"

detector: DeepfakeDetector = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Load the model once at startup."""
    global detector
    detector = DeepfakeDetector(model_path=MODEL_PATH)
    yield


app = FastAPI(title="Deepfake Video Detector API", lifespan=lifespan)

# Enable CORS for all origins
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

class PredictionResponse(BaseModel):
    prediction: str
    confidence: float
    confidence_pct: str


@app.post("/predict", response_model=PredictionResponse)
async def predict_video(file: UploadFile = File(...)):
    if not file.filename.lower().endswith((".mp4", ".avi", ".mov", ".mkv", ".webm")):
        raise HTTPException(status_code=400, detail="Unsupported video format.")

    tmp_path = None
    try:
        # Save upload to a temp file
        suffix = os.path.splitext(file.filename)[1]
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
            shutil.copyfileobj(file.file, tmp)
            tmp_path = tmp.name

        prediction, confidence = detector.predict(tmp_path)

        return PredictionResponse(
            prediction=prediction,
            confidence=round(confidence, 4),
            confidence_pct=f"{confidence * 100:.2f}%",
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        if tmp_path and os.path.exists(tmp_path):
            os.remove(tmp_path)


@app.get("/health")
async def health():
    return {"status": "ok", "model_loaded": detector is not None}
