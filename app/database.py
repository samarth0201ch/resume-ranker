"""MonogoDB connection and base database classes"""
from datetime import datetime
from typing import Optional, List
from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase
from pydantic import BaseModel, Field
from app.config import settings

#pydantic models for mongodb
class ExtractedEntities(BaseModel):
    """structured entities extracted from a resume"""
    name: Optional[str]= None
    email: Optional[str]= None
    phone: Optional[str]= None
    summary: Optional[str]= None
    skills: List[str]= Field(default_factory=list)
    experience: List[dict]= Field(default_factory=list)
    education: List[dict]= Field(default_factory=list)

class RankingResult(BaseModel):
    """scoring and justification for a resume"""
    score: int= Field(ge=1, le=10)
    justification: str

class ResumeDocument(BaseModel):
    """individual resume processing data"""
    original_filename: str
    storage_path: str
    extracted_text_path: Optional[str]= None
    processing_status: str= "pending"
    extracted_entities: Optional[ExtractedEntities]= None
    ranking_result: Optional[RankingResult]= None
    error_message: Optional[str]= None

class JobDescriptionDetails(BaseModel):
    """job description file details"""
    original_filename: str
    storage_path: str
    text_content: Optional[str]= None

class JobDocument(BaseModel):
    """main job document stored in mongodb"""
    job_id: str
    status: str= "pending"
    created_at: datetime= Field(default_factory= datetime.utcnow)
    completed_at: Optional[datetime]= None
    job_description_details: Optional[JobDescriptionDetails]= None
    resumes: List[ResumeDocument]= Field(default_factory= list)

#mongodb connection management
class Database:
    """async monogdb database connection manager"""
    client: Optional[AsyncIOMotorClient]= None
    db: Optional[AsyncIOMotorDatabase]= None

    @classmethod
    async def connect(cls):
        """establish connection to mongodb"""
        cls.client= AsyncIOMotorClient(settings.mongodb_url)
        cls.db = cls.client[settings.mongo_db_name]
        print(f"connection to the database is established : {settings.mongo_db_name}")
    
    @classmethod
    async def disconnect(cls):
        """disconencting the mongodb"""
        if cls.client:
            cls.client.close()
            print("disconnected to mongodb")
    
    @classmethod
    def get_jobs_collection(cls):
        """get the jobs collection"""
        if cls.db is None:
            raise RuntimeError("database not connected, call Database.connect()")
        return cls.db.jobs

#database helper functions
async def create_job(job_doc: JobDocument)-> None:
    """insert a new job document in the mongodb"""
    collection= Database.get_jobs_collection()
    doc_dict = job_doc.model_dump()
    doc_dict["_id"]= doc_dict.pop("job_id")
    await collection.insert_one(doc_dict)

async def get_job(job_id: str)-> Optional[dict]:
    """retrieve a job document by job_id"""
    collection= Database.get_jobs_collection()
    job= await collection.find_one({"_id": job_id})
    if job:
        job["job_id"] = job.pop("_id")
    return job

async def update_job_status(job_id: str, status: str)-> None:
    """update the status of the job"""
    collection= Database.get_jobs_collection()
    update_data= {"status": status}
    if status== "completed":
        update_data["completed_at"]= datetime.utcnow()
    await collection.update_one({"_id": job_id}, {"$set": update_data})

async def update_job_description(job_id: str, jd_details: JobDescriptionDetails)-> None:
    """update the job description in the job document"""
    collection= Database.get_jobs_collection()
    await collection.update_one(
        {"_id": job_id},
        {"$set": {"job_description_details": jd_details.model_dump()}}
    )

async def add_resume_to_job(job_id: str, resume: ResumeDocument)-> None:
    """add a resume document to the job's resume array"""
    collection= Database.get_jobs_collection()
    await collection.update_one(
        {"_id": job_id},
        {"$push": {"resumes": resume.model_dump()}}
    )

async def update_resume_in_job(
        job_id: str,
        original_filename: str,
        update_data: dict
        )-> None:
    """update sepecific fields of a resume within a document"""
    collection= Database.get_jobs_collection()
    await collection.update_one(
        {"_id": job_id, "resumes.original_filename": original_filename},
        {"$set": {f"resumes.$.{k}": v for k, v in update_data.items()}}
    )

async def sort_resume_by_score(job_id: str)-> str:
    """sort the resume array by ranking_result.score in descending order"""
    collection= Database.get_jobs_collection()
    job= await collection.find_one({"_id": job_id})
    if job and "resumes" in job:
        resumes= job["resumes"]
        #sort by score (handle None scores by placing them at the end)
        resumes.sort(
            key= lambda r: r.get("ranking_result", {}).get("score", 0) if r.get("ranking_result") else 0,
            reverse= True
        )
        await collection.update_one(
            {"_id": job_id},
            {"$set": {"resumes": resumes}}
        )