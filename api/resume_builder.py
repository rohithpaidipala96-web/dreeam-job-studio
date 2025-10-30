from typing import List, Dict, Optional
from pydantic import BaseModel
import json
from pathlib import Path
import openai
import os

class ResumeSection(BaseModel):
    title: str
    content: List[str]

class Resume(BaseModel):
    contact: Dict[str, str]
    summary: str
    experience: List[ResumeSection]
    education: List[ResumeSection]
    skills: List[str]
    certifications: Optional[List[str]] = None

class ResumeBuilder:
    def __init__(self, data_dir: str):
        self.data_dir = Path(data_dir)
        self.resumes_dir = self.data_dir / "resumes"
        self.templates_file = self.data_dir / "resume_templates.json"
        
        # Create directories
        self.resumes_dir.mkdir(parents=True, exist_ok=True)
        
        # Initialize OpenAI if key is available
        self.openai_available = bool(os.getenv("OPENAI_API_KEY"))

    def save_resume(self, user_id: str, resume: Resume):
        """Save a resume for a user"""
        file_path = self.resumes_dir / f"{user_id}.json"
        with open(file_path, 'w') as f:
            json.dump(resume.dict(), f, indent=2)

    def get_resume(self, user_id: str) -> Optional[Resume]:
        """Get a user's resume if it exists"""
        file_path = self.resumes_dir / f"{user_id}.json"
        if file_path.exists():
            with open(file_path) as f:
                data = json.load(f)
                return Resume(**data)
        return None

    async def get_ai_suggestions(self, role: str, experience: str) -> Dict[str, List[str]]:
        """Get AI-powered suggestions for resume content"""
        if not self.openai_available:
            return {
                "skills": ["AI suggestions not available - OpenAI API key not configured"],
                "bullets": ["AI suggestions not available - OpenAI API key not configured"]
            }

        prompt = f"""
        Role: {role}
        Experience: {experience}

        Please suggest:
        1. Key skills that would be valuable for this role
        2. Professional bullet points describing the experience
        """

        response = await openai.ChatCompletion.acreate(
            model="gpt-3.5-turbo",
            messages=[{
                "role": "system",
                "content": "You are a professional resume writer and career coach."
            }, {
                "role": "user",
                "content": prompt
            }]
        )

        # Parse the response
        content = response.choices[0].message.content
        skills = []
        bullets = []

        parsing_skills = False
        parsing_bullets = False
        
        for line in content.split('\n'):
            line = line.strip()
            if 'skills:' in line.lower():
                parsing_skills = True
                parsing_bullets = False
                continue
            elif 'bullet points:' in line.lower():
                parsing_skills = False
                parsing_bullets = True
                continue
                
            if parsing_skills and line:
                if line.startswith('- '):
                    skills.append(line[2:])
                elif line.startswith('• '):
                    skills.append(line[2:])
                else:
                    skills.append(line)
                    
            if parsing_bullets and line:
                if line.startswith('- '):
                    bullets.append(line[2:])
                elif line.startswith('• '):
                    bullets.append(line[2:])
                else:
                    bullets.append(line)

        return {
            "skills": skills,
            "bullets": bullets
        }

    def generate_pdf(self, resume: Resume) -> bytes:
        """Generate a PDF version of the resume"""
        # This is a placeholder - we'll implement PDF generation later
        # Could use libraries like reportlab or WeasyPrint
        return b"PDF generation not implemented yet"