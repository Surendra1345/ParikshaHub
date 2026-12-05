"""The posts of the fictional Saptagiri board: 40 departments and 3,200 vacancies.

Department names, duties and pay are made up for this demonstration.
"""

from dataclasses import dataclass

QUALIFICATIONS = ("10th", "12th", "diploma", "graduate", "postgraduate")
MAX_CHOICES = 5


@dataclass(frozen=True)
class Post:
    code: str
    department: str
    title: str
    description: str
    qualification: str  # the lowest that is accepted
    vacancies: int
    monthly_pay: tuple[int, int]  # rupees


# department, officer post, lowest qualification, what the officer does
_DEPARTMENTS = (
    (
        "Revenue",
        "Revenue Inspector",
        "graduate",
        "Keeps land records, inspects sites and issues certificates.",
    ),
    (
        "School Education",
        "Assistant Education Officer",
        "postgraduate",
        "Inspects schools and follows up on results.",
    ),
    (
        "Higher Education",
        "Academic Section Officer",
        "postgraduate",
        "Handles college approvals and academic files.",
    ),
    ("Health", "Health Inspector", "diploma", "Checks sanitation and reports outbreaks of disease."),
    ("Family Welfare", "Welfare Programme Officer", "graduate", "Runs mother and child welfare programmes."),
    (
        "Agriculture",
        "Agriculture Extension Officer",
        "graduate",
        "Advises farmers on crops, soil and schemes.",
    ),
    (
        "Horticulture",
        "Horticulture Officer",
        "graduate",
        "Supports orchards, vegetable growing and nurseries.",
    ),
    ("Animal Husbandry", "Livestock Supervisor", "diploma", "Organises vaccination and livestock services."),
    (
        "Fisheries",
        "Fisheries Development Officer",
        "graduate",
        "Manages fishing licences and fish farming schemes.",
    ),
    ("Forest", "Forest Section Officer", "12th", "Patrols forest sections and protects wildlife."),
    ("Environment", "Environment Inspector", "graduate", "Checks that factories follow pollution limits."),
    ("Water Resources", "Irrigation Work Inspector", "diploma", "Inspects canals, tanks and repair works."),
    ("Roads and Buildings", "Junior Engineer", "diploma", "Supervises road and building construction."),
    (
        "Rural Development",
        "Village Development Officer",
        "graduate",
        "Delivers rural schemes and village accounts.",
    ),
    ("Panchayat Raj", "Panchayat Secretary", "graduate", "Runs the village council office and its records."),
    (
        "Municipal Administration",
        "Municipal Revenue Officer",
        "graduate",
        "Assesses and collects town taxes.",
    ),
    ("Urban Planning", "Planning Assistant", "diploma", "Checks building plans against town rules."),
    ("Transport", "Motor Vehicle Inspector", "diploma", "Tests vehicles and enforces road transport rules."),
    ("Energy", "Electrical Inspector", "diploma", "Checks electrical installations for safety."),
    (
        "Industries",
        "Industrial Promotion Officer",
        "graduate",
        "Helps small industries register and get support.",
    ),
    ("Mines and Geology", "Mines Inspector", "graduate", "Inspects quarries and checks royalty payments."),
    ("Labour", "Assistant Labour Officer", "graduate", "Handles wage complaints and workplace inspections."),
    ("Employment and Training", "Training Officer", "diploma", "Runs skill courses and placement drives."),
    ("Social Welfare", "Hostel Welfare Officer", "graduate", "Manages welfare hostels and student support."),
    ("Tribal Welfare", "Tribal Welfare Inspector", "graduate", "Follows up schemes in tribal areas."),
    ("Minority Welfare", "Welfare Scheme Officer", "graduate", "Processes scholarships and loan schemes."),
    (
        "Women and Child Development",
        "Child Protection Officer",
        "postgraduate",
        "Looks after cases of children at risk.",
    ),
    (
        "Food and Civil Supplies",
        "Civil Supplies Inspector",
        "graduate",
        "Inspects ration shops and food stocks.",
    ),
    ("Cooperation", "Cooperative Inspector", "graduate", "Audits cooperative societies."),
    ("Finance", "Accounts Officer", "postgraduate", "Prepares budgets and checks spending."),
    ("Treasury", "Treasury Accountant", "graduate", "Passes bills and keeps government accounts."),
    ("Commercial Taxes", "Commercial Tax Inspector", "graduate", "Checks tax returns of businesses."),
    ("Registration and Stamps", "Sub-Registrar Assistant", "graduate", "Registers property documents."),
    ("Excise", "Excise Inspector", "graduate", "Enforces licence and excise rules."),
    ("Home", "Section Officer", "graduate", "Processes administrative files and replies."),
    ("Fire Services", "Station Fire Officer", "12th", "Leads a fire and rescue crew."),
    (
        "Information and Public Relations",
        "Public Relations Officer",
        "postgraduate",
        "Writes releases and informs the public.",
    ),
    ("Tourism and Culture", "Tourism Officer", "graduate", "Promotes sites and maintains visitor services."),
    (
        "Youth and Sports",
        "Sports Development Officer",
        "graduate",
        "Organises sports programmes and facilities.",
    ),
    ("Economics and Statistics", "Statistical Investigator", "graduate", "Collects and checks survey data."),
)


def _build() -> tuple[Post, ...]:
    posts: list[Post] = []
    for number, (department, officer, qualification, duties) in enumerate(_DEPARTMENTS, start=1):
        prefix = f"D{number:02d}"
        posts += [
            Post(
                f"{prefix}-OF",
                department,
                officer,
                duties,
                qualification,
                12 + 16 * (number % 2),
                (42_000, 1_15_000),
            ),
            Post(
                f"{prefix}-JA",
                department,
                "Junior Assistant",
                "Maintains files, drafts letters and enters records on computer.",
                "12th",
                45,
                (25_000, 80_000),
            ),
            Post(
                f"{prefix}-OS",
                department,
                "Office Subordinate",
                "Moves files, looks after the office and helps visitors.",
                "10th",
                15,
                (20_000, 61_000),
            ),
        ]
    return tuple(posts)


POSTS = _build()
BY_CODE = {post.code: post for post in POSTS}


def qualifies(qualification: str, post: Post) -> bool:
    return QUALIFICATIONS.index(qualification) >= QUALIFICATIONS.index(post.qualification)
