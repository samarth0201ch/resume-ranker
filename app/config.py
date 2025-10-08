"""config file for the resume ranker"""

from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    """application configurations settings loaded from env variables"""
    #mongodb configuration
    mongodb_url: str
    mongo_db_name: str
    #openai configuration
    openai_api_key: str
    openai_model: str= "gpt-4o-mini"
    #application settings
    storage_path: Path= Path("./storage")
    max_resume_count: int= 30
    max_file_size_mb: int= 4
    concurrent_llm_calls: int= 5
    #server configuration
    host: str= "0.0.0.0"
    port: int= 8000
    #llm model config
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False
    )
    @property
    def max_file_size_bytes(self)-> int:
        """convert MB to bytes for file size validation"""
        return self.max_file_size_mb*1024*1024
    def get_job_storage_path(self, job_id: str)-> Path:
        """get the storage path for a specific job"""
        return self.storage_path / job_id
    def get_extracted_text_path(self, job_id:str)-> Path:
        """get the extracted text subfolder path for a specific job"""
        return self.get_job_storage_path(job_id)/"extracted_text"

#global setting instance
settings= Settings()