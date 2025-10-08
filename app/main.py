"""FastAPI application with endpoints for bulk resume ranking."""
from typing import List
import uuid
import uvicorn
from fastapi import FastAPI, UploadFile, File, HTTPException, BackgroundTasks
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from app.config import settings
from app.database import Database, create_job, get_job, JobDocument
from app.processor import processor
from app.config import settings

#initialize FastAPI app
app = FastAPI(
    title="bulk resume ranking system",
    description="process and rank multiple resumes against job descriptions using LLM analysis",
    version="1.0.0"
)
#add CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  #in production, replace with your frontend URL
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.on_event("startup")
async def startup_event():
    """connect to MongoDB on application startup."""
    await Database.connect()
    # Ensure storage directory exists
    settings.storage_path.mkdir(parents=True, exist_ok=True)

@app.on_event("shutdown")
async def shutdown_event():
    """disconnect from MongoDB on application shutdown."""
    await Database.disconnect()

@app.get("/")
async def root():
    """health check endpoint."""
    return {
        "message": "Bulk Resume Ranking System API",
        "status": "operational",
        "version": "1.0.0"
    }

@app.post("/api/v1/jobs/rank")
async def create_ranking_job(
    background_tasks: BackgroundTasks,
    resumes: List[UploadFile] = File(...),
    job_description: UploadFile = File(...)
):
    """
    create a new resume ranking job.
    validates files, creates job entry, and starts background processing.
    returns - 202 Accepted with job_id
    """
    #validation 1: check resume count
    if len(resumes) > settings.max_resume_count:
        raise HTTPException(
            status_code= 413,
            detail= f"exceeded max file count of {settings.max_resume_count}. received {len(resumes)} resumes."
        )
    if len(resumes)== 0:
        raise HTTPException(
            status_code= 400,
            detail= "at least one resume file is required."
        )
    #validation 2: check file sizes
    for resume in resumes:
        #get file size by seeking to end
        await resume.seek(0)  #start at beginning
        content= await resume.read()
        file_size= len(content)
        await resume.seek(0)  #reset to beginning for later processing
        if file_size > settings.max_file_size_bytes:
            raise HTTPException(
                status_code=413,
                detail=f"file '{resume.filename}' exceeds {settings.max_file_size_mb}MB limit."
            )
    #check job description file size
    await job_description.seek(0)
    content = await job_description.read()
    jd_size = len(content)
    await job_description.seek(0)
    if jd_size > settings.max_file_size_bytes:
        raise HTTPException(
            status_code=413,
            detail=f"job description file '{job_description.filename}' exceeds {settings.max_file_size_mb}MB limit."
        )
    #validation 3: check file types (basic check)
    allowed_extensions = {".pdf", ".txt", ".docx"}
    for resume in resumes:
        ext = resume.filename.lower().split(".")[-1]
        if f".{ext}" not in allowed_extensions:
            raise HTTPException(
                status_code= 400,
                detail= f"file '{resume.filename}' has unsupported format. only PDF, TXT, and DOCX are allowed."
            )
    jd_ext= job_description.filename.lower().split(".")[-1]
    if f".{jd_ext}" not in allowed_extensions:
        raise HTTPException(
            status_code= 400,
            detail= f"job description file '{job_description.filename}' has unsupported format."
        )
    #generate unique job ID
    job_id = str(uuid.uuid4())
    #create initial job document in database
    job_doc = JobDocument(job_id=job_id, status= "pending")
    await create_job(job_doc)
    #start background processing
    background_tasks.add_task(
        processor.process_job,
        job_id,
        resumes,
        job_description
    )
    #return immediate response
    return JSONResponse(
        status_code=202,
        content={
            "job_id": job_id,
            "message": "job accepted. processing has started in the background.",
            "status": "pending"
        }
    )

@app.get("/api/v1/jobs/{job_id}")
async def get_job_status(job_id: str):
    """
    get the current status of a job
    returns - Job status and metadata (without full results)
    """
    job = await get_job(job_id)
    if not job:
        raise HTTPException(
            status_code= 404,
            detail= f"job with ID '{job_id}' not found."
        )
    #remove mongodb _id
    if "_id" in job:
        del job["_id"]
    #return summary information
    return {
        "job_id": job["job_id"],
        "status": job["status"],
        "created_at": job["created_at"],
        "completed_at": job.get("completed_at"),
        "total_resumes": len(job.get("resumes", [])),
        "completed_resumes": sum(
            1 for r in job.get("resumes", [])
            if r.get("processing_status") == "completed"
        ),
        "failed_resumes": sum(
            1 for r in job.get("resumes", [])
            if r.get("processing_status") == "failed"
        )
    }

@app.get("/api/v1/jobs/{job_id}/results")
async def get_job_results(job_id: str):
    """
    get the complete results of a completed job
    returns - Full job document with all resume rankings
    """
    job = await get_job(job_id)
    if not job:
        raise HTTPException(
            status_code=404,
            detail=f"Job with ID '{job_id}' not found."
        )
    if job["status"] != "completed":
        raise HTTPException(
            status_code=400,
            detail=f"Job is not yet completed. Current status: {job['status']}"
        )
    #remove MongoDB's _id field for cleaner response
    if "_id" in job:
        del job["_id"]
    return job
if __name__ == "__main__":
    uvicorn.run(
        "app.main:app",  #<- points to the 'app' object in app/main.py
        host=settings.host,
        port=settings.port,
        reload=True
    )