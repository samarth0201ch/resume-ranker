"""Background job processor for resume ranking system"""
import asyncio
import traceback
from pathlib import Path
from typing import List
import fitz #pymupdf
from fastapi import UploadFile
from app.config import settings
from app.database import(
    update_job_status,
    update_job_description,
    add_resume_to_job,
    update_resume_in_job,
    sort_resume_by_score,
    JobDescriptionDetails,
    ResumeDocument,
    ExtractedEntities,
    RankingResult
)
from app.workflow import ResumeAnalysisWorkflow

class BackgroundProcessor:
    """orchestrates the complete background processing workflow"""
    def __init__(self):
        self.workflow = ResumeAnalysisWorkflow()
        #semaphore to limit concurrent llm calls
        self.semaphore= asyncio.Semaphore(settings.concurrent_llm_calls)
    
    async def process_job(
            self,
            job_id: str,
            resumes: List[UploadFile],
            job_description: UploadFile
            )-> None:
        """
        main entry point for background processing
        steps - 
        1 initialise and save files
        2 extract text from pdfs
        3 process resume through llm workflow (concurrent)
        4 finalise the job        
        """
        try:
            #update status to processing
            await update_job_status(job_id, "processing")
            #step 1 - initialise and save files
            job_path= settings.get_job_storage_path(job_id)
            extracted_text_path= settings.get_extracted_text_path(job_id)
            job_path.mkdir(parents= True, exist_ok= True)
            extracted_text_path.mkdir(parents= True, exist_ok= True)
            #save and process job description
            jd_text= await self._save_and_extract_job_description(
                job_id, job_description, job_path
            )
            #save all resume files and create database entries
            resume_files= await self._save_resume_files(
                job_id, resumes, job_path
            )
            #step 2 - extract text from pdfs
            await self._extract_text_from_resumes(
                job_id, resume_files, extracted_text_path
            )
            #step 3 - process resume through llm workflow (concurrent)
            await self._process_resumes_with_llm(
                job_id, resume_files, jd_text, extracted_text_path
            )
            #step 4 - finalise the job
            await sort_resume_by_score(job_id)
            await update_job_status(job_id, "completed")
        except Exception as e:
            await update_job_status(job_id, "failed")
            error_msg = f"job {job_id} failed - {str(e)}"
            print("=" * 80)
            print(error_msg)
            print("=" * 80)
            print("FULL TRACEBACK:")
            print(traceback.format_exc())
            print("=" * 80)
            # if any step fails, mark job as failed
            await update_job_status(job_id, "failed")
            print(f"job {job_id} failed - {str(e)}")
    
    async def _save_and_extract_job_description(
            self,
            job_id: str,
            jd_file: UploadFile,
            job_path: Path
            )-> str:
        """save job description file and extract its text"""
        #save file
        jd_path= job_path/ jd_file.filename
        content= await jd_file.read()
        jd_path.write_bytes(content)
        #extract text
        jd_text = self._extract_text_from_pdf(jd_path)
        #update database
        jd_details= JobDescriptionDetails(
            original_filename= jd_file.filename,
            storage_path= str(jd_path),
            text_content= jd_text
        )
        await update_job_description(job_id, jd_details)
        return jd_text
    
    async def _save_resume_files(
            self,
            job_id: str,
            resumes: List[UploadFile],
            job_path: Path
            )-> List[tuple[str, Path]]:
        """
        save all resume files and create database entries
        returns - list of (filename, filepath) tuples
        """
        resume_files= []
        for resume in resumes:
            #save file
            resume_path= job_path/ resume.filename
            content= await resume.read()
            resume_path.write_bytes(content)
            #create database entry
            resume_doc= ResumeDocument(
                original_filename= resume.filename,
                storage_path= str(resume_path),
                processing_status= "pending"
            )
            await add_resume_to_job(job_id, resume_doc)
            resume_files.append((resume.filename, resume_path))
        return resume_files
    
    async def _extract_text_from_resumes(
            self,
            job_id: str,
            resume_files: List[tuple[str, Path]],
            extracted_text_path: Path
            )-> None:
        """extract text from all resume pdfs"""
        for filename, file_path in resume_files:
            try:
                #extract text using pymupdf
                text= self._extract_text_from_pdf(file_path)
                #save extracted text to file
                text_file_path= extracted_text_path/ f"{file_path.stem}.txt"
                text_file_path.write_text(text, encoding= "utf-8")
                #update database
                await update_resume_in_job(
                    job_id,
                    filename,
                    {
                        "extracted_text_path": str(text_file_path),
                        "processing_status": "processing"
                    }
                )
            except Exception as e:
                #mark this resume as failed
                await update_resume_in_job(
                    job_id,
                    filename,
                    {
                        "processing_status": "failed",
                        "error_message": f"Text extraction failed: {str(e)}"
                    }
                )
    
    def _extract_text_from_pdf(self, pdf_path: Path)-> str:
        """extract text from pdf file using pymupdf"""
        text_parts= []
        with fitz.open(pdf_path) as doc:
            for page in doc:
                text_parts.append(page.get_text())
        return "\n\n".join(text_parts)
    
    async def _process_resumes_with_llm(
            self,
            job_id: str,
            resume_files: List[tuple[str, Path]],
            job_description_text: str,
            extracted_text_path: Path
            )-> None:
        """process all resumes through llm workflow concurrently, use semaphore to limit the concurrent calls"""
        tasks= []
        for filename, _ in resume_files:
            task= self._process_single_resume(
                job_id,
                filename,
                job_description_text,
                extracted_text_path
            )
            tasks.append(task)
        #wait for all the resume processing
        await asyncio.gather(*tasks, return_exceptions= True)
    
    async def _process_single_resume(
            self,
            job_id: str,
            filename: str,
            job_description_text: str,
            extracted_text_path: Path
            )-> None:
        """process a single resume through 2 stage llm workflow, controlled by semaphore for concurrency limit"""
        async with self.semaphore:
            try:
                #read extracted text
                text_file= extracted_text_path/ f"{Path(filename).stem}.txt"
                resume_text= text_file.read_text(encoding= "utf-8")
                #run 2 stage workflow
                entities, ranking= await self.workflow.analyze_resume(
                    resume_text,
                    job_description_text
                )
                #update database with result
                await update_resume_in_job(
                    job_id,
                    filename,
                    {
                        "extracted_entities": ExtractedEntities(**entities).model_dump(),
                        "ranking_result": RankingResult(**ranking).model_dump(),
                        "processing_status": "completed"
                    }
                )
            except Exception as e:
                #mark resmue as failed
                await update_resume_in_job(
                    job_id,
                    filename,
                    {
                        "processing_status": "failed",
                        "error_message": f"llm processing failed: {str(e)}"
                    }
                )
# Global processor instance
processor = BackgroundProcessor()