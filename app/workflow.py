"""llama-index workflow for 2 step resume analysis"""
import json
from typing import Dict, Any
from llama_index.core import Settings
from llama_index.llms.openai import OpenAI
from app.config import settings
from app.prompt import ENTITY_EXTRACTION_PROMPT, SCORING_PROMPT

class ResumeAnalysisWorkflow:
    """2 stage LLM workflow for resume entity extraction and scoring"""
    
    def __init__(self):
        """initialise with openai llm"""
        #configure llamaindex with openAI
        self.llm= OpenAI(
            model= settings.openai_model,
            api_key= settings.openai_api_key,
            temprature= 0.1 #low temperature for consistent, factual extraction
        )
        Settings.llm = self.llm
    
    async def extract_entities(self, resume_text: str)-> Dict[str, Any]:
        """
        stage A - extract structured entities from the resume text
        args - resume_text: raw text extracted from the resume pdf
        returns - dictionary containing extracted entities(name, email, skills, etc)
        """
        try:
            #format the prompt with resume text
            prompt= ENTITY_EXTRACTION_PROMPT.format(resume_text= resume_text)
            #call llm
            response= await self.llm.acomplete(prompt)
            response_text= response.text.strip()
            #parse json response
            #handle markdown code blocks if present
            if response_text.startswith("```json"):
                response_text=  response_text.split("```json")[1].split("```")[0].strip()
            elif response_text.startswith("```"):
                response_text= response_text.split("```")[1].split("```")[0].strip()
            entities= json.loads(response_text)
            return entities
        except json.JSONDecodeError as e:
            #if json parsing fails, return error structure
            return {
                "name": None,
                "email": None,
                "phone": None,
                "summary": None,
                "skills": [],
                "experience": [],
                "education": [],
                "error": f"failed to parse llm response: {str(e)}"
            }
        except Exception as e:
            return{
                "name": None,
                "email": None,
                "phone": None,
                "summary": None,
                "skills": [],
                "experience": [],
                "education": [],
                "error": f"entity extraction failed: {str(e)}"
            }
    
    async def score_resume(
            self,
            job_description: str,
            resume_entities: Dict[str, Any]
            )-> Dict[str, Any]:
        """
        stage B - score resume against job description and provide justification
        args - job_description: full text of the job description, resume_entities: structured entity from stage A
        returns - dictionary containing score (1-10) and justifucation string
        """
        try:
            #convert entities to formatted string for the prompt
            entities_str= json.dumps(resume_entities, indent= 2)
            #format the prompt
            prompt= SCORING_PROMPT.format(
                job_description= job_description,
                resume_entities= entities_str
            )
            response = await self.llm.acomplete(prompt)
            response_text = response.text.strip()
            #parse json response
            if response_text.startswith("```json"):
                response_text=  response_text.split("```json")[1].split("```")[0].strip()
            elif response_text.startswith("```"):
                response_text= response_text.split("```")[1].split("```")[0].strip()
            
            result= json.loads(response_text)
            if not result:
                return {
                    "score": 5,
                    "justification": "error: empty result after parsing"
                    }
            justification= result.get("justification", "No justification provided")
            if isinstance(justification, list):
                justification= "\n".join(justification)  #convert list to string
            #validates the score if its in range or not
            score= result.get("score", 1)
            if not isinstance(score, int) or score< 1 or score> 10:
                score= 5 #defualt to middle score if invalid
            return{
                "score": score,
                "justification": justification
            }
        except json.JSONDecodeError as e:
            print(f"JSON Decode Error: {e}")
            print(f"Response was: {response_text if 'response_text' in locals() else 'No response'}")
            return{
                "score": 1,
                "justification": f"Error: Failed to parse scoring response - {str(e)}"
            }
        except Exception as e:
            print(f"Scoring Error: {e}")
            return {
                "score": 1,
                "justification": f"Error: Scoring failed - {str(e)}"
            }
    
    async def analyze_resume(
            self,
            resume_text: str,
            job_description: str
            )-> tuple[Dict[str, Any], Dict[str, Any]]:
        """
        complete 2-stage analysis - extract entities and then score
        args - resume_text: raw text from resume, job_description: full job description text
        returns - tuple of (extracted_entities, ranking_result)
        """
        #stage A - entities extraction
        entities= await self.extract_entities(resume_text)
        #stage B - scoring
        ranking= await self.score_resume(job_description, entities)
        return entities, ranking