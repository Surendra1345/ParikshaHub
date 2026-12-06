export interface Role {
  id: string;
  name: string;
  summary: string;
  tasks: string[];
  /** Tasks that already have a screen. */
  links?: Record<string, string>;
}

export const roles: Role[] = [
  { id: "candidate", name: "Candidate", summary: "Apply, pay, get the admit card and see results.",
    links: { "Download the admit card": "/dashboard", "View the result and why marks changed": "/result", "See posts and descriptions": "/posts", "Apply with three district preferences": "/apply", "Pay the ₹500 fee": "/dashboard" },
    tasks: ["See posts and descriptions", "Apply with three district preferences", "Pay the ₹500 fee", "Claim a fee waiver",
      "Download the admit card", "File answer key objections", "View the result and why marks changed"] },
  { id: "controller", name: "Exam controller", summary: "Centres, seat allocation and publication.",
    links: { "Manage centres and seats": "/allocation", "Run seat allocation": "/allocation", "Cancel a centre": "/allocation", "Release admit cards": "/allocation", "Schedule result publication": "/staff" },
    tasks: ["Manage centres and seats", "Run seat allocation", "Cancel a centre", "Release admit cards",
      "Schedule result publication"] },
  { id: "finance", name: "Finance", summary: "Fees, refunds and payment mismatches.",
    links: { "Monitor payments": "/staff", "Track refunds": "/staff" },
    tasks: ["Monitor payments", "Resolve gateway mismatches", "Approve waivers", "Track refunds"] },
  { id: "scanning", name: "Scanning operator", summary: "Sheet uploads and manual review.",
    links: { "Watch hub uploads": "/staff", "Review unreadable sheets": "/staff" },
    tasks: ["Watch hub uploads", "Review unreadable sheets", "Resolve attendance conflicts"] },
  { id: "expert", name: "Subject expert", summary: "Answer keys and objections.",
    links: { "Publish the provisional key": "/staff", "Publish the revised key": "/staff" },
    tasks: ["Publish the provisional key", "Decide objections", "Publish the revised key"] },
  { id: "department", name: "Recruiting department", summary: "Selected candidates for its posts.",
    links: { "View the selection list": "/staff", "Follow corrections and revisions": "/staff" },
    tasks: ["View the selection list", "Follow corrections and revisions"] },
];
