"""Help-centre articles for Tidewater, a fictional file backup service."""

ARTICLES: dict[str, tuple[str, str]] = {
    "retention": (
        "How long backups are kept",
        "Tidewater keeps daily snapshots for 30 days on the Standard plan. "
        "The Pro plan keeps daily snapshots for 180 days and monthly snapshots for 7 years.",
    ),
    "restore": (
        "Restoring files",
        "You can restore a single file or a whole folder from the web console. "
        "Restores of more than 500 GB are shipped on an encrypted drive within 3 business days.",
    ),
    "encryption": (
        "Encryption",
        "Files are encrypted on your device with AES-256 before upload. "
        "If you choose a private key, Tidewater cannot reset it or read your data.",
    ),
    "pricing": (
        "Plans and prices",
        "Standard costs 6 dollars per month for 1 TB. Pro costs 14 dollars per month for 5 TB "
        "and adds monthly snapshots.",
    ),
    "devices": (
        "Supported devices",
        "The desktop agent runs on Windows 11, macOS 14 or later and Ubuntu 22.04. "
        "Phones are backed up through the mobile app, which uploads only on Wi-Fi by default.",
    ),
    "bandwidth": (
        "Upload speed limits",
        "The agent uses up to 50 percent of your upload bandwidth during work hours. "
        "You can change the limit or set a schedule under Settings, Network.",
    ),
    "versioning": (
        "File versions",
        "Every change to a file creates a new version. Standard keeps 30 versions per file; "
        "Pro keeps unlimited versions within the retention period.",
    ),
    "deletion": (
        "Deleted files",
        "Files you delete on your computer stay in the backup for 30 days, then they are removed. "
        "Pro customers can extend this to 1 year.",
    ),
    "sharing": (
        "Sharing a backup file",
        "You can share a file from the backup with a link that expires after 7 days. "
        "Links can require a password and can be revoked at any time.",
    ),
    "two_factor": (
        "Two-factor sign-in",
        "Two-factor sign-in is required for all accounts. You can use an authenticator app or a security key; "
        "text messages are not supported.",
    ),
    "family": (
        "Family accounts",
        "A family account covers up to 5 people with separate private storage. "
        "The account owner sees storage use but never the files of other members.",
    ),
    "cancel": (
        "Cancelling a plan",
        "When you cancel, your backups stay available for 14 days so you can download them. "
        "After that, all data is deleted and cannot be recovered.",
    ),
    "seed": (
        "First backup by drive",
        "For a first backup larger than 2 TB you can mail us a drive. "
        "We upload it in our data centre and return the drive within 10 business days.",
    ),
    "regions": (
        "Where data is stored",
        "Data is stored in the region you choose when you sign up: Frankfurt, Virginia or Singapore. "
        "The region cannot be changed later without a new account.",
    ),
    "support": (
        "Contacting support",
        "Support answers by chat from 8:00 to 20:00 Central European Time on weekdays. "
        "Pro customers also get phone support.",
    ),
    "exclusions": (
        "Excluded files",
        "System folders, temporary files and files larger than 100 GB are skipped by default. "
        "You can add your own exclusions by folder or file type.",
    ),
}
