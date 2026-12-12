# Local demonstration

Start with README.md. All participants use fictional `.example` addresses and Mailpit captures every message. Never replace them with real recipients for the offline walkthrough.

1. Sign in at http://localhost:8000 using the platform-owner account you created during setup. Open **Platform overview**. Demo Bank and Demo Hospital have separate workspaces. The seeded plan limits are configurable demonstration defaults, not promised commercial limits.
2. Sign out, then sign in using `admin@bank.example` and its generated password from `.demo-credentials.txt`. Open People & departments. Invite `new.staff@bank.example` or import this UTF-8 CSV:

```csv
name,email,department
New Staff,new.staff@bank.example,Finance
```

Preview and confirm the import. Existing memberships are skipped without password/role changes. Use Mailpit to open the invitation, choose a password and accept it. Invited memberships reserve seats. A replacement invitation expires earlier links.

3. Open Simulations → the **Demo draft · Document share** campaign. Edit the start time to the current local time (Asia/Karachi), leave the end in the future and All day checked. Select the intended fictional employees and save. Review the participant list. Submit for approval, approve as company admin and select Schedule sending. A security manager cannot approve a campaign when approval is required. The other sample campaign is already scheduled for tomorrow.
4. Keep the worker running, or run `python manage.py runworker --once` until the due preparation and email jobs are processed. Open http://localhost:8025 and inspect a message for the selected participant. One person receives one message. The application reports **SMTP accepted**, not proven inbox delivery.
5. Open Review the notice. Loading the link records a unique fetch; it does not count as an interaction. Select Continue. Read the educational feedback. Refreshing/repeating the action does not duplicate the assignment or the unique interaction count.
6. Sign in as that employee, using their generated demo password. Open My learning → the newest matching lesson. Read the material, select **I've read the lesson**, answer all five questions and submit. An 80% score passes by default. Download the PDF certificate. A course certificate is evidence of course completion, not an accredited qualification.
7. In a separate Mailpit message, select the report link and confirm it. GET alone does not report the email. To test the human review inbox, sign in as the employee, open Report a message, and paste fictional evidence. Sign in as `security@bank.example` to classify the ticket, add a response and resolve it. The employee sees only their own tickets.
8. As the bank administrator, check Reports & progress. Select columns, apply filters, save a view and download CSV/PDF. Accepted, unknown and failed outcomes are separate. Fetches can include automated scanners. Rates use accepted recipients from the same filtered cohort. Seeded historical rows explicitly say **Demo fixture**.
9. Sign out, sign in as a hospital user and paste a bank workspace URL. Access is denied. Employee users also cannot browse the staff list, other employees' certificates or billing.
10. As DPO, edit Demo Bank's subscription to suspended. Pending campaign sending stops. The bank administrator retains billing access; employees cannot continue tenant activity. Trial expiry/past-due allows already assigned learning only within the configured grace period. Restore the plan and have the bank administrator explicitly resume the campaign. Restoring a subscription never automatically releases paused sends.

Optional MFA check: Account security → Set up two-factor authentication. Enter the manual secret into an authenticator app, confirm the password/code, and save the one-time recovery codes privately. Sign out and sign in again. Production requires MFA for company administrators and DPO.

If the initial seed has already been modified, create a new campaign instead of expecting a pristine draft. `seed_demo` deliberately leaves existing demo companies and passwords unchanged.
