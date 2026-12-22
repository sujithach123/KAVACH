# KAVACH UI prototype

Open `index.html` directly in a browser, or run `python -m http.server 8000` in this directory and open http://localhost:8000. No npm or external dependencies are needed. The Python simulation repository is preserved.

## Design and interface

The app uses a white/neutral Swiss editorial design, Klein blue (#002FA7), high-contrast type, restrained borders and a consistent grid. The default view shows the next decision, protected stock and feasible demand in one scan. The operational demo and January 2021 historical evidence are explicitly separate.

- Overview: quantities, decision and round workflow.
- Offer & intake: edit versioned terms before reservation; anonymous intake and authorised eligibility review.
- Supply & funding: physical stock, protected commitments, separate funding and stock, dates and pickup capacity.
- Plan: ordinary vs funded access, explicit approval, unresolved quantities. Affordability cases use the sponsored stock in this simplified demo; pooled purchasing requires verification and is not automatically approved.
- Bookings & pickup: only approved stock can be reserved. Partial quantities require consent; issues cannot exceed a reservation; collection date determines timeliness.
- Outcomes: local audit record, reconciliation, CSV and print.
- Farmer view: simplified English/Telugu guidance and an anonymous request receipt. Operator-entered terms remain in their original language and need reviewed translation before deployment.
- Nivar simulation: original district dataset, recovery and capacity controls, sensitivity, filter, sort and CSV.
- Sources: reported totals, methodology and caveats.

The sample offer and records are illustrative. Browser localStorage is not secure or durable production storage. Do not enter personal information. The prototype has no authentication, real payments, server-side concurrency, actual field stock or live partner integrations.

## Refresh historical data
Run the existing Python model, then:

```
python frontend/build_frontend.py
```

The browser uses the same district-level floor formula with integer percentage inputs. Original model and tests remain unchanged.

## Design choices
- Trust: distinguish request, eligibility, approval, reservation and handover. No simulated number is presented as observed impact.
- Reduce task burden: a consistent next action, plain status words, separate operational and research sections.
- Prevent errors: limits, consent, no double issue, confirmation before reset and protected reservations.
- Accessibility: keyboard focus, labels, responsive table scrolling, reduced-motion support, semantic headings, status text in addition to colour. Full accessibility and field usability testing remain future work.
