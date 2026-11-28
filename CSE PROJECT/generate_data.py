import random
import pandas as pd

random.seed(42)

TEMPLATES = {
    "Billing & Payments": {
        "High": [
            "My card was charged twice today for the same order and I need an urgent refund.",
            "Unauthorized payment was charged to my account without permission, please fix immediately.",
            "Checkout crashed with an error but my bank card was still charged twice.",
            "Urgent billing fraud: an unauthorized charge appeared on my statement this morning.",
            "Double charged on my annual plan and my account is now locked out.",
            "Payment failed during checkout yet funds were deducted twice and stuck pending.",
            "Urgent refund needed because an unauthorized recurring charge drained my card.",
            "Critical billing error overcharged my invoice and locked workspace access immediately.",
            "My debit card keeps getting charged repeatedly after a failed payment attempt.",
            "Fraudulent duplicate charge hit my billing statement and I cannot cancel it.",
            "Unauthorized withdrawal appeared on my invoice and I need urgent help right away.",
            "Account suspended immediately after your system double charged my saved card.",
        ],
        "Medium": [
            "My recent invoice shows the wrong billing address and needs a correction.",
            "The promo discount code failed to apply at checkout even though it is valid.",
            "Tax details are missing on my recent payment receipt, please send an updated copy.",
            "My billing cycle date changed unexpectedly after upgrading my subscription.",
            "The invoice download button is broken and gives a blank PDF page.",
            "I need an updated copy of last month's paid invoice for our expense report.",
            "My payment receipt is still showing pending after two days.",
            "The wrong currency appeared on my monthly invoice after updating my card.",
            "Coupon discount disappeared at checkout before I confirmed the invoice.",
            "Need confirmation that my old card was removed after switching billing methods.",
        ],
        "Low": [
            "Where can I view older billing statements from last year?",
            "How do I update my billing email address for future receipts?",
            "Quick question: can I change my monthly billing reminder date?",
            "Wondering how currency conversion is shown on monthly invoices.",
            "Love the clean billing portal, just asking if I can add a card nickname.",
            "Is there a guide explaining quarterly versus monthly billing options?",
            "General question about whether prepaid cards work for standard plans.",
            "Just checking where to download the standard billing guide and FAQ.",
        ],
    },
    "Account & Security": {
        "High": [
            "My account was hacked and someone changed my email, please lock it immediately.",
            "Unauthorized login from an unknown device breached my account, urgent help needed.",
            "Security breach alert: someone disabled two-factor authentication on my account.",
            "My account is locked out after repeated unauthorized login attempts right now.",
            "Urgent: my credentials look compromised and an attacker is inside my profile.",
            "Unauthorized profile edits happened while I was offline, I think I was hacked.",
            "Someone hijacked my active session and locked me out of my account immediately.",
            "Critical security issue: unknown API keys were created in my hacked account.",
            "Suspicious password resets keep arriving and my account appears breached.",
            "My recovery phone was changed by an unauthorized user and I am locked out.",
            "Urgent account takeover: my security alerts are being forwarded elsewhere.",
            "Account compromised right before a live payment, please freeze access immediately.",
        ],
        "Medium": [
            "My password reset email is delayed and not arriving in my inbox.",
            "Two-factor verification code keeps showing invalid on my phone.",
            "Signed out unexpectedly and my backup recovery codes failed to work.",
            "The account verification link expired before I could open it.",
            "Authenticator sync error is blocking normal sign-in on my laptop.",
            "Cannot find the option to update my security question in settings.",
            "Email change confirmation is still pending after several hours.",
            "Single sign-on keeps redirecting back to login with a session error.",
            "My login session expires too quickly while filling out forms.",
            "Unable to sign out an old device from my active sessions list.",
        ],
        "Low": [
            "How do I change my display name and profile photo in settings?",
            "Where can I view my login history inside account preferences?",
            "Quick question: can I upload a custom avatar for my profile?",
            "Wondering how to update my contact phone number in profile settings.",
            "How do I download a copy of my basic account details?",
            "Appreciate the security layout, small suggestion to add profile themes.",
            "Where can I adjust email notification preferences for my account?",
            "General question about linking a secondary email for notifications.",
        ],
    },
    "Technical Issue": {
        "High": [
            "The website is completely down and customers cannot place orders right now.",
            "Critical server error 500 crashed checkout for everyone, urgent fix needed.",
            "The app freezes and crashes immediately every time I try to save work.",
            "Urgent outage: data loss happened after the system crashed mid-update.",
            "Service outage is blocking access to our entire dashboard right now.",
            "All requests are timing out and the live platform is completely down.",
            "Software crashes immediately on launch after today's update, blocking all work.",
            "Critical database error crashed form submissions across the entire site.",
            "Blank screen outage on every page and nothing responds, urgent help needed.",
            "Uploaded files vanished after a fatal server crash during sync.",
            "System outage stopped all customer orders and throws error 500 immediately.",
            "Dashboard crashed completely and locked our team out of live records.",
        ],
        "Medium": [
            "Pages load very slowly and search filters hang for several seconds.",
            "Exporting CSV reports fails intermittently on larger ticket lists.",
            "In-app notifications are delayed by several hours after events occur.",
            "Attachment preview fails to render PDF files inside Chrome.",
            "Long forms time out early and clear my typed details.",
            "Charts load slowly and sometimes need a manual refresh to appear.",
            "Sorting the table by date shows records in the wrong order.",
            "Pagination skips page two when a category filter is enabled.",
            "Copying text from the ticket panel adds extra blank lines.",
            "Print preview cuts off the right side of exported summaries.",
        ],
        "Low": [
            "Minor alignment shift on the settings page at smaller zoom levels.",
            "Tooltip text on the help icon looks slightly clipped on narrow screens.",
            "Suggestion to add a keyboard shortcut for quick search in the navbar.",
            "Small spacing difference between two buttons in the page footer.",
            "Love using the platform, quick question about keyboard shortcuts.",
            "Tiny spelling typo on one of the secondary help labels.",
            "Wondering if there is a setting to remember my preferred table sort.",
            "General question about which browser versions are recommended in the guide.",
        ],
    },
    "Delivery & Service": {
        "High": [
            "Urgent shipment marked delivered but never arrived and package is missing.",
            "My order was delivered to the wrong address with sensitive items missing, urgent!",
            "Service technician missed our critical repair window and system is still down.",
            "Entire bulk order arrived badly damaged and completely unusable for today.",
            "Courier marked parcel delivered without signature and high-value item is missing.",
            "Critical service line dropped completely with an urgent outage right now.",
            "Urgent medical parcel is missing in transit past its safe delivery window.",
            "High-value equipment arrived shattered and damaged inside a torn box.",
            "Replacement hardware never dispatched while our main unit is completely dead.",
            "Emergency installation crew never arrived and left our office offline immediately.",
        ],
        "Medium": [
            "My delivery is delayed three days past the estimated arrival date.",
            "Shipment tracking is stuck and has not updated since leaving the hub.",
            "Received the wrong item size and need an exchange scheduled.",
            "My delivery slot was rescheduled without advance notice.",
            "Package arrived with a crushed outer box although the item looks intact.",
            "Scheduled support callback was delayed and missed my time window.",
            "One small accessory was missing from my multi-item delivery.",
            "Updated delivery address has not appeared on the courier label yet.",
            "Return pickup driver missed the confirmed afternoon window.",
            "Service visit was only partially completed and needs a follow-up.",
        ],
        "Low": [
            "Can I leave gate instructions for the courier ahead of delivery?",
            "Quick question: how do I check tracking links once an order ships?",
            "Wondering what typical shipping times are for standard delivery.",
            "How do I change my default delivery preference for future orders?",
            "General question about whether weekend delivery is offered in my city.",
            "Awesome packaging on my last order, quick question about recycling labels.",
            "Where can I find the guide on local pickup points near me?",
            "Just checking how early delivery reminder emails are sent.",
        ],
    },
    "General Inquiry": {
        "High": [
            "My account was hacked and I need urgent help immediately.",
            "Urgent billing fraud charged my card twice and locked my account.",
            "The entire website is down right now causing a critical outage.",
            "Unauthorized charges and a security breach just hit our team account.",
            "Critical data loss hit our workspace and nobody can sign in immediately.",
            "Emergency outage crashed our live workflow for every user right now.",
        ],
        "Medium": [
            "Need clarification on plan limits before upgrading our subscription.",
            "How long does account verification usually take when it is delayed?",
            "Looking for steps to fix an intermittent bulk import error.",
            "Can two team members share access if our current seat assignment is wrong?",
            "Question about expected response times after a delayed ticket reply.",
            "Need help transferring workspace ownership after a settings error.",
            "Wondering why archived tickets are missing from our team export.",
            "Our team needs help fixing onboarding invites that expired early.",
        ],
        "Low": [
            "Where can I find the user guide and frequently asked questions?",
            "Do you have a newsletter or product release notes page?",
            "Quick question on how to reach support for general feedback.",
            "Can I submit a feature suggestion for upcoming releases?",
            "Looking for general information about how SolveX works.",
            "Great experience so far, where is the link to the privacy policy?",
            "Wondering if there are short walkthrough guides for new users.",
            "Just wanted to say thanks for the smooth experience and clean design.",
        ],
    },
}

FILLERS_PREFIX = [
    "",
    "",
    "",
    "Hi team, ",
    "Hello support, ",
    "Please help: ",
    "Quick note - ",
    "Hey there, ",
]

FILLERS_SUFFIX = [
    "",
    "",
    "",
    " Please look into this.",
    " Thanks for checking.",
    " Need this sorted out.",
    " Let me know the next step.",
    " Appreciate any help.",
]

TIERS = ["Free", "Standard", "VIP", "Enterprise"]


def mutate_text(text: str, rng: random.Random) -> str:
    if rng.random() < 0.25:
        text = text.lower()
    if rng.random() < 0.18:
        text = (
            text.replace("account", "acount")
            .replace("receive", "recieve")
            .replace("please", "pls")
        )
    if rng.random() < 0.15:
        text = text.rstrip(".") + "!!"
    return text


def assign_priority(base_priority: str, tier: str, rng: random.Random) -> str:
    p = base_priority
    if p == "Medium" and tier == "Enterprise" and rng.random() < 0.12:
        p = "High"
    elif p == "Low" and tier in ("VIP", "Enterprise") and rng.random() < 0.08:
        p = "Medium"

    roll = rng.random()
    if roll < 0.05:
        if p in ("High", "Low"):
            return "Medium"
        return rng.choice(["High", "Low"])
    return p


def generate_dataset(n_rows: int = 1500, output_csv: str = "complaints.csv") -> pd.DataFrame:
    rng = random.Random(42)
    rows = []
    categories = list(TEMPLATES.keys())
    base_priorities = ["Low", "Medium", "High"]

    for i in range(1, n_rows + 1):
        ctype = rng.choice(categories)
        base_prio = rng.choices(base_priorities, weights=[0.30, 0.38, 0.32], k=1)[0]
        tier = rng.choice(TIERS)

        pool = TEMPLATES[ctype][base_prio]
        base_template = rng.choice(pool)
        priority = assign_priority(base_prio, tier, rng)

        prefix = rng.choice(FILLERS_PREFIX)
        suffix = rng.choice(FILLERS_SUFFIX)
        full_text = mutate_text(f"{prefix}{base_template}{suffix}".strip(), rng)

        rows.append(
            {
                "Complaint_ID": f"CMP-{10000 + i}",
                "Base_Template": base_template,
                "Complaint_Text": full_text,
                "Complaint_Type": ctype,
                "Customer_Tier": tier,
                "Priority": priority,
            }
        )

    df = pd.DataFrame(rows)
    df.to_csv(output_csv, index=False)
    print(f"Generated {len(df)} rows in {output_csv}")
    print(df["Priority"].value_counts())
    return df


if __name__ == "__main__":
    generate_dataset()