from typing import List, Optional, Dict
from datetime import datetime, timedelta
from pydantic import BaseModel
import json
import os
from pathlib import Path

class ApplicationStatus(BaseModel):
    SAVED = "Saved"
    APPLIED = "Applied"
    INTERVIEWING = "Interviewing"
    OFFER = "Offer"
    REJECTED = "Rejected"

class ApplicationAnalytics(BaseModel):
    total_applications: int
    applications_by_status: Dict[str, int]
    applications_by_company: Dict[str, int]
    response_rate: float
    average_response_time: float
    success_rate: float
    most_active_companies: List[Dict[str, any]]
    recent_activity: List[Dict[str, any]]

class ApplicationTracker:
    def __init__(self, data_dir: str):
        self.data_dir = Path(data_dir)
        self.applications_file = self.data_dir / "applications.json"
        self.analytics_file = self.data_dir / "analytics.json"
        
        # Create directory if it doesn't exist
        self.data_dir.mkdir(parents=True, exist_ok=True)
        
        # Initialize files if they don't exist
        if not self.applications_file.exists():
            self._save_applications([])
        if not self.analytics_file.exists():
            self._save_analytics({})

    def _save_applications(self, data: List[dict]):
        with open(self.applications_file, 'w') as f:
            json.dump(data, f, indent=2)

    def _save_analytics(self, data: dict):
        with open(self.analytics_file, 'w') as f:
            json.dump(data, f, indent=2)

    def _load_applications(self) -> List[dict]:
        with open(self.applications_file) as f:
            return json.load(f)

    def add_application(self, application: dict):
        """Add a new job application"""
        applications = self._load_applications()
        application['created_at'] = datetime.now().isoformat()
        application['updated_at'] = datetime.now().isoformat()
        application['status_history'] = [{
            'status': application['status'],
            'date': datetime.now().isoformat(),
            'notes': application.get('notes', '')
        }]
        applications.append(application)
        self._save_applications(applications)
        self.update_analytics()

    def update_application(self, app_id: str, updates: dict):
        """Update an existing application"""
        applications = self._load_applications()
        for app in applications:
            if app['id'] == app_id:
                if 'status' in updates and updates['status'] != app['status']:
                    app['status_history'].append({
                        'status': updates['status'],
                        'date': datetime.now().isoformat(),
                        'notes': updates.get('notes', '')
                    })
                app.update(updates)
                app['updated_at'] = datetime.now().isoformat()
                break
        self._save_applications(applications)
        self.update_analytics()

    def get_analytics(self) -> ApplicationAnalytics:
        """Generate analytics from application data"""
        applications = self._load_applications()
        
        # Basic counts
        total = len(applications)
        by_status = {}
        by_company = {}
        responses = 0
        response_times = []
        success_count = 0
        
        for app in applications:
            # Count by status
            status = app['status']
            by_status[status] = by_status.get(status, 0) + 1
            
            # Count by company
            company = app['company']
            by_company[company] = by_company.get(company, 0) + 1
            
            # Calculate response rate and times
            if status != ApplicationStatus.SAVED:
                responses += 1
                applied_date = datetime.fromisoformat(app['created_at'])
                first_response = None
                for history in app['status_history']:
                    if history['status'] != ApplicationStatus.SAVED:
                        first_response = datetime.fromisoformat(history['date'])
                        break
                if first_response:
                    response_times.append((first_response - applied_date).days)
            
            # Calculate success rate
            if status in [ApplicationStatus.INTERVIEWING, ApplicationStatus.OFFER]:
                success_count += 1
        
        # Calculate averages
        response_rate = responses / total if total > 0 else 0
        avg_response_time = sum(response_times) / len(response_times) if response_times else 0
        success_rate = success_count / total if total > 0 else 0
        
        # Get most active companies
        most_active = sorted(
            [{"company": k, "count": v} for k, v in by_company.items()],
            key=lambda x: x["count"],
            reverse=True
        )[:5]
        
        # Get recent activity
        recent = sorted(
            applications,
            key=lambda x: x["updated_at"],
            reverse=True
        )[:5]
        
        return ApplicationAnalytics(
            total_applications=total,
            applications_by_status=by_status,
            applications_by_company=by_company,
            response_rate=response_rate,
            average_response_time=avg_response_time,
            success_rate=success_rate,
            most_active_companies=most_active,
            recent_activity=recent
        )