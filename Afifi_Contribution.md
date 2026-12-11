## 2. Users & Channels

### User Roles

Deskora supports three account roles:

- **Customer:** Can submit orders, report problems, track requests, view published FAQs, and access their account profile.
- **Agent:** Can manage orders and tickets, assign requests, update statuses and priorities, reply to tickets, add internal notes, and manage FAQs.
- **Admin:** Has the same core staff functionality as an agent, with additional permission to delete another staff member's internal ticket notes within their own company. Ticket access is company-scoped.

**Guests:** Visitors without an account can access public pages, submit orders and problem reports, track requests, browse FAQs, and access sign-in or registration.

### Communication Channels

- **Website portal:** Customers submit orders through `/submit-order`.
- **Report Problem form:** Customers create trackable support tickets through `/report-problem`.
- **Request tracking:** Customers check request status through `/track`.
- **In-app replies:** Staff can post public ticket replies visible to customers.
- **Internal notes:** Staff can communicate internally through private ticket notes.
- **JSON API:** Provides order and ticket operations and other application endpoints.

### Channels Not Implemented

- **Email:** Email addresses are collected and stored, but email delivery is not implemented.
- **WhatsApp:** No WhatsApp integration was found.

The Report Problem form serves as Deskora's implemented help/support form.

## 6. Team Workflow

Each team member works on their own branch and commits their changes to that branch:

- Mohamad Afifi (team leader) — `Afifi.agent.md`
- Abdullah — `Abdullah`
- Selim — `mohamad-afifi/selim`
- Ahmed — `docs/ahmed-on-abdullah`

The team reviews contributions before merging them into `main`. After merging, the team checks the final root `AGENTS.md` to ensure all seven assignment sections are included.
