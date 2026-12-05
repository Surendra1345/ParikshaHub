export interface Role {
  id: string;
  name: string;
  summary: string;
  tasks: string[];
}

export const roles: Role[] = [
  { id: "candidate", name: "Candidate", summary: "Apply, pay, get the admit card and see results.",
    tasks: ["Apply with three district preferences", "Pay the ₹500 fee or claim a waiver",
      "Download the admit card", "File answer key objections", "View the result and why marks changed"] },
  { id: "controller", name: "Exam controller", summary: "Centres, seat allocation and publication.",
    tasks: ["Manage centres and seats", "Run seat allocation", "Cancel a centre", "Release admit cards",
      "Schedule result publication"] },
  { id: "finance", name: "Finance", summary: "Fees, refunds and payment mismatches.",
    tasks: ["Monitor payments", "Resolve gateway mismatches", "Approve waivers", "Track refunds"] },
  { id: "scanning", name: "Scanning operator", summary: "Sheet uploads and manual review.",
    tasks: ["Watch hub uploads", "Review unreadable sheets", "Resolve attendance conflicts"] },
  { id: "expert", name: "Subject expert", summary: "Answer keys and objections.",
    tasks: ["Publish the provisional key", "Decide objections", "Publish the revised key"] },
  { id: "department", name: "Recruiting department", summary: "Selected candidates for its posts.",
    tasks: ["View the selection list", "Follow corrections and revisions"] },
];
