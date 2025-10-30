from typing import List, Dict, Optional
from pydantic import BaseModel
import json
from pathlib import Path
import random
from datetime import datetime

class InterviewQuestion(BaseModel):
    question: str
    category: str
    difficulty: str
    sample_answer: str
    tips: List[str]

class InterviewPrep:
    def __init__(self, data_dir: str):
        self.data_dir = Path(data_dir)
        self.questions_file = self.data_dir / "interview_questions.json"
        self.user_progress_dir = self.data_dir / "interview_progress"
        
        # Create directories
        self.user_progress_dir.mkdir(parents=True, exist_ok=True)
        
        # Initialize question bank if it doesn't exist
        if not self.questions_file.exists():
            self._initialize_question_bank()

    def _initialize_question_bank(self):
        """Initialize with some default questions"""
        questions = {
            "IT Support / Help Desk": [
                {
                    "question": "How would you handle an urgent printer issue affecting multiple users?",
                    "category": "Technical Support",
                    "difficulty": "Medium",
                    "sample_answer": "I would first check the print server status, then verify network connectivity. If those are fine, I'd check the printer's physical status and queue. For immediate workaround, I'd redirect users to alternate printers while resolving the root cause.",
                    "tips": [
                        "Emphasize prioritization skills",
                        "Mention communication with affected users",
                        "Discuss documentation of the issue"
                    ]
                }
                # Add more questions for each role
            ]
        }
        
        with open(self.questions_file, 'w') as f:
            json.dump(questions, f, indent=2)

    def get_practice_questions(self, role: str, count: int = 5) -> List[InterviewQuestion]:
        """Get practice questions for a specific role"""
        with open(self.questions_file) as f:
            all_questions = json.load(f)
        
        role_questions = all_questions.get(role, [])
        selected = random.sample(role_questions, min(count, len(role_questions)))
        return [InterviewQuestion(**q) for q in selected]

    def save_user_answer(self, user_id: str, question_id: str, answer: str):
        """Save a user's practice answer"""
        file_path = self.user_progress_dir / f"{user_id}_answers.json"
        
        # Load existing answers
        if file_path.exists():
            with open(file_path) as f:
                answers = json.load(f)
        else:
            answers = {}
        
        # Add new answer
        answers[question_id] = {
            "answer": answer,
            "timestamp": datetime.now().isoformat()
        }
        
        # Save updated answers
        with open(file_path, 'w') as f:
            json.dump(answers, f, indent=2)

    def get_user_progress(self, user_id: str) -> Dict:
        """Get user's interview preparation progress"""
        file_path = self.user_progress_dir / f"{user_id}_answers.json"
        if not file_path.exists():
            return {
                "questions_answered": 0,
                "practice_sessions": 0,
                "last_session": None
            }
            
        with open(file_path) as f:
            answers = json.load(f)
            
        # Calculate progress metrics
        return {
            "questions_answered": len(answers),
            "practice_sessions": len(set(a["timestamp"].split("T")[0] for a in answers.values())),
            "last_session": max(a["timestamp"] for a in answers.values())
        }