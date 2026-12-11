# P3. Late delivery report

Data files in this folder: `p3_shipments.csv`, `p3_holidays.txt`

Every shipment has a time by which we promised to deliver it. The operations team wants to know, for each hub, how many shipments were delivered late, so that they can act on the worst hubs.

Build a small web app that shows, per hub: shipments due, shipments delivered on time, shipments breached, and the breach percentage. Take the report date as **2026-12-08**. Hubs don't deliver on their holidays.

## Rules

- You have **1 hour**. Any language, any AI tool.  
- Your solution must **open in a browser** at a local URL. Streamlit or plain Flask are good options, but any stack is fine. One plain page with a table is enough. No marks for styling.  
- Data files must load from your repo folder, not from fixed paths on your laptop.  
- Create a **public GitHub repo** named `rvce-build-<your-name>-<student-id>-p3` and paste its link in the shared sheet **by the end of the build window**. Commits after the window ends do not count.  
- Commit as you go: at least **3 commits**, not one upload at the end.  
- This problem is **deliberately incomplete**. Assumptions must be **yours, not the AI's**. AI may implement, it may not decide.  
- **Declare first:** your FIRST commit must be an `ASSUMPTIONS.md` file listing the calls you are making on the open points you spotted, nothing else. Code in the first commit voids the declaration.  
- Your `SUBMIT.md` must have five short sections: **How to run** (one command plus the exact URL), **My first prompt** (exact words plus tool name), **Assumptions I made**, **One thing the AI got wrong and how I caught it**, **One bug I hit and how I fixed it**, **What I would do with more time**.  
- Only calls naming real row IDs score. Generic lines like assumed clean data score zero.

## Words you need

- **Shipment:** one parcel being delivered to a customer. `shipment_id` is its unique ID.  
- **Hub:** a local warehouse that riders start their deliveries from.