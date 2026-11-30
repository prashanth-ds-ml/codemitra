from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

# Ensure src/ and src/trip_splitter/ are in sys.path regardless of execution context
_current_dir = Path(__file__).resolve().parent
_src_dir = _current_dir.parent
for _p in [str(_current_dir), str(_src_dir)]:
    if _p not in sys.path:
        sys.path.insert(0, _p)

import matplotlib.pyplot as plt
import pandas as pd
import streamlit as st
from pymongo import MongoClient

try:
    from trip_splitter.config import get_config
    from trip_splitter.utils import compute_balances, optimize_settlements
except ImportError:
    from config import get_config
    from utils import compute_balances, optimize_settlements

st.set_page_config(page_title="Trip Splitter", page_icon="🌊", layout="wide")


# ---------- DB & CONFIG INITIALIZATION ----------

# 1. Try to load config from secrets or environment variables
cfg = None
try:
    cfg = get_config(st_secrets=getattr(st, "secrets", None))
except Exception:
    cfg = None

mongo_uri = None
db_name = "Trips"
is_demo = st.session_state.get("demo_mode", False)

if cfg and cfg.get("mongo", {}).get("uri"):
    mongo_uri = cfg["mongo"]["uri"]
    db_name = cfg["mongo"].get("db_name", "Trips")
elif st.session_state.get("custom_mongo_uri"):
    mongo_uri = st.session_state["custom_mongo_uri"]
    db_name = st.session_state.get("custom_db_name", "Trips")


# 2. If no MongoDB credentials and not in demo mode, show setup options
if not mongo_uri and not is_demo:
    st.markdown("<h1 style='text-align: center;'>🌊 Trip Expense Splitter 🏄‍♂️</h1>", unsafe_allow_html=True)
    st.markdown("<p style='text-align: center; color: gray;'>Privacy-first, self-hostable group expense manager</p>", unsafe_allow_html=True)
    st.markdown("---")

    col_info, col_setup = st.columns([1, 1], gap="large")

    with col_info:
        st.subheader("🚀 Quick Test / Demo Mode")
        st.write(
            "Want to try Trip Splitter immediately without setting up a database? "
            "You can run the app in **Demo Mode** using an in-memory database pre-loaded with a sample trip!"
        )
        if st.button("✨ Launch Demo Mode (Instant)", type="primary", use_container_width=True):
            st.session_state["demo_mode"] = True
            st.rerun()

    with col_setup:
        st.subheader("🔐 Connect to MongoDB")
        st.write("Enter your MongoDB Atlas URI below to connect directly:")
        with st.form("manual_mongo_form"):
            manual_uri = st.text_input(
                "MongoDB Connection URI",
                type="password",
                placeholder="mongodb+srv://user:password@cluster.mongodb.net/",
            )
            manual_db = st.text_input("Database Name", value="Trips")
            connect_btn = st.form_submit_button("Connect", use_container_width=True)

        if connect_btn:
            if not manual_uri.strip():
                st.warning("Please enter a valid MongoDB URI.")
            else:
                st.session_state["custom_mongo_uri"] = manual_uri.strip()
                st.session_state["custom_db_name"] = manual_db.strip() or "Trips"
                st.rerun()

    with st.expander("📁 How to configure permanent secrets (.streamlit/secrets.toml)"):
        st.markdown(
            """
            To persist your connection without typing it every time, create a `.streamlit/secrets.toml` file in the project root:

            ```toml
            [mongo]
            uri = "mongodb+srv://<username>:<password>@cluster0.xxxxxx.mongodb.net/"
            db_name = "Trips"
            ```

            Or set the environment variable:
            ```bash
            export MONGO_URI="mongodb+srv://<username>:<password>@cluster0.xxxxxx.mongodb.net/"
            ```
            """
        )
    st.stop()


# 3. Connect to Database (Real MongoDB or Mock)
if is_demo:
    import mongomock

    if "demo_client" not in st.session_state:
        demo_client = mongomock.MongoClient()
        demo_db = demo_client[db_name]
        demo_trip_cfg = demo_db["Trip_names"]

        # Seed sample data for demonstration
        sample_participants = ["CR", "PALLE", "DOG", "NANI", "BABA", "VACHU", "GODA"]
        sample_categories = ["Food", "Fuel", "Stay", "Travel", "Activities", "Misc"]

        demo_trip_cfg.insert_one(
            {
                "trip_name": "Mulki Surf Trip 2026",
                "participants": sample_participants,
                "categories": sample_categories,
                "created_at": datetime.now().isoformat(),
            }
        )

        sample_trip_coll = demo_db["Mulki Surf Trip 2026"]
        sample_trip_coll.insert_many(
            [
                {
                    "type": "expense",
                    "paid_by": "CR",
                    "amount": 4200.0,
                    "description": "Surf lessons & board rentals",
                    "category": "Activities",
                    "included": sample_participants,
                    "timestamp": datetime.now().strftime("%Y-%m-%d"),
                },
                {
                    "type": "expense",
                    "paid_by": "PALLE",
                    "amount": 2100.0,
                    "description": "Beach cafe seafood lunch",
                    "category": "Food",
                    "included": ["CR", "PALLE", "DOG", "NANI"],
                    "timestamp": datetime.now().strftime("%Y-%m-%d"),
                },
                {
                    "type": "expense",
                    "paid_by": "DOG",
                    "amount": 2800.0,
                    "description": "Highway fuel and tolls",
                    "category": "Fuel",
                    "included": sample_participants,
                    "timestamp": datetime.now().strftime("%Y-%m-%d"),
                },
            ]
        )
        st.session_state["demo_client"] = demo_client

    client = st.session_state["demo_client"]
    db = client[db_name]
else:
    try:
        client = MongoClient(mongo_uri, serverSelectionTimeoutMS=5000)
        # Test connection
        client.admin.command("ping")
        db = client[db_name]
    except Exception as conn_err:
        st.error(f"❌ Failed to connect to MongoDB: {conn_err}")
        st.info(
            "Please check that your URI is valid, credentials are correct, "
            "and that MongoDB Atlas Network Access whitelist allows IP `0.0.0.0/0`."
        )
        col_retry, col_demo = st.columns(2)
        with col_retry:
            if st.button("🔄 Try Again"):
                st.session_state.pop("custom_mongo_uri", None)
                st.rerun()
        with col_demo:
            if st.button("✨ Switch to Demo Mode"):
                st.session_state["demo_mode"] = True
                st.session_state.pop("custom_mongo_uri", None)
                st.rerun()
        st.stop()

TRIP_CONFIG_COLLECTION = db["Trip_names"]


# ---------- SIDEBAR: TRIP MANAGEMENT ----------

with st.sidebar:
    st.title("🗺️ Trips")

    if is_demo:
        st.info("💡 **Demo Mode (In-Memory)**")
        if st.button("🔌 Exit Demo / Connect DB"):
            st.session_state["demo_mode"] = False
            st.session_state.pop("custom_mongo_uri", None)
            st.session_state.pop("demo_client", None)
            st.rerun()
        st.markdown("---")

    # Load existing trips
    trip_docs = list(TRIP_CONFIG_COLLECTION.find({}, {"_id": 0}))
    trip_names = list(dict.fromkeys([t["trip_name"] for t in trip_docs if "trip_name" in t]))

    selected_trip = st.selectbox(
        "Select trip",
        options=["-- Select a trip --"] + trip_names,
        index=1 if (is_demo and trip_names) else 0,
    )

    st.markdown("---")
    # ---- Create new trip ----
    with st.expander("➕ Create new trip"):
        with st.form("new_trip_form"):
            new_trip_name = st.text_input("Trip name", placeholder="e.g. Goa Vacation 2026")
            participants_input = st.text_input(
                "Participants (comma-separated)",
                placeholder="e.g. CR, PALLE, DOG, NANI, BABA, VACHU, GODA",
            )
            categories_input = st.text_input(
                "Categories (comma-separated)",
                value="Food, Fuel, Stay, Travel, Activities, Misc",
            )
            create_btn = st.form_submit_button("Create trip", use_container_width=True)

        if create_btn:
            clean_trip_name = new_trip_name.strip()
            if not clean_trip_name:
                st.warning("Trip name cannot be empty.")
            elif not participants_input.strip():
                st.warning("Please enter at least one participant.")
            elif clean_trip_name in trip_names:
                st.warning("A trip with this name already exists. Choose a different name.")
            else:
                participants = list(
                    dict.fromkeys([p.strip() for p in participants_input.split(",") if p.strip()])
                )
                categories = list(
                    dict.fromkeys([c.strip() for c in categories_input.split(",") if c.strip()])
                )
                TRIP_CONFIG_COLLECTION.insert_one(
                    {
                        "trip_name": clean_trip_name,
                        "participants": participants,
                        "categories": categories,
                        "created_at": datetime.now().isoformat(),
                    }
                )
                st.success(f"Trip '{clean_trip_name}' created. Select it from the dropdown above.")
                st.rerun()

    # ---- Manage participants for selected trip ----
    if selected_trip and selected_trip != "-- Select a trip --":
        st.markdown("---")
        with st.expander("👥 Manage participants"):
            trip_cfg = TRIP_CONFIG_COLLECTION.find_one(
                {"trip_name": selected_trip}, {"_id": 0, "participants": 1}
            )
            current_participants = trip_cfg.get("participants", []) if trip_cfg else []

            if current_participants:
                st.caption("Current participants:")
                st.write(", ".join(current_participants))
            else:
                st.caption("No participants configured yet.")

            new_participant = st.text_input(
                "Add new participant",
                placeholder="e.g. ALEX",
                key="add_participant_input",
            )

            if st.button("Add participant", key="add_participant_button", use_container_width=True):
                np_clean = new_participant.strip()
                if not np_clean:
                    st.warning("Participant name cannot be empty.")
                elif np_clean in current_participants:
                    st.info(f"'{np_clean}' is already in the participant list.")
                else:
                    TRIP_CONFIG_COLLECTION.update_one(
                        {"trip_name": selected_trip},
                        {"$addToSet": {"participants": np_clean}},
                    )
                    st.success(f"Added '{np_clean}' to participants.")
                    st.rerun()


# ---------- MAIN HEADER ----------

st.markdown("<h1 style='text-align: center;'>🌊 Trip Expense Splitter 🏄‍♂️</h1>", unsafe_allow_html=True)

if not selected_trip or selected_trip == "-- Select a trip --":
    st.info("👈 Select a trip from the sidebar or create a new one to get started.")
    st.stop()

# Load selected trip config
trip_config = TRIP_CONFIG_COLLECTION.find_one({"trip_name": selected_trip}, {"_id": 0})
if not trip_config:
    st.error("Selected trip configuration not found. Please re-create the trip.")
    st.stop()

participants = trip_config.get("participants", [])
default_categories = trip_config.get(
    "categories",
    ["Food", "Fuel", "Stay", "Travel", "Activities", "Misc"],
)

trip_collection = db[selected_trip]


# ---------- LOAD EXPENSES ----------

def fetch_expenses():
    return list(trip_collection.find({"type": "expense"}))


expenses = fetch_expenses()


# ---------- ADD EXPENSE UI ----------

st.markdown("---")
st.subheader(f"➕ Add New Expense – {selected_trip}")

if not participants:
    st.warning("This trip has no participants configured. Add participants in the sidebar.")
else:
    with st.container():
        col1, col2 = st.columns(2)
        with col1:
            paid_by = st.selectbox("👤 Paid By", participants, key="add_expense_paid_by")
            amount = st.number_input("💸 Amount (₹)", min_value=0.0, step=100.0, key="add_expense_amount")
            description = st.text_input("📝 Description", placeholder="e.g. Hotel, Taxi, Dinner", key="add_expense_desc")

        with col2:
            existing_cats = list({e.get("category", "") for e in expenses if e.get("category")})
            all_categories = sorted(list(set(existing_cats + default_categories)))
            category_selection = st.selectbox(
                "🏷️ Select Category",
                all_categories + ["Other (Type below)"],
                key="add_expense_cat_sel",
            )
            custom_category = ""
            if category_selection == "Other (Type below)":
                custom_category = st.text_input(
                    "✏️ Custom Category", placeholder="e.g. Ice Cream, Tolls", key="add_expense_custom_cat"
                )
                category = custom_category.strip()
            else:
                category = category_selection

        excluded_people = st.multiselect(
            "🙅‍♂️ Exclude people from split (optional)",
            participants,
            default=[],
            key="add_expense_excluded",
        )

        if st.button("✅ Add Expense", use_container_width=True, type="primary"):
            if paid_by and amount > 0 and category:
                included_people = [p for p in participants if p not in excluded_people]
                if not included_people:
                    st.warning("At least one person must be included in the split.")
                else:
                    expense = {
                        "type": "expense",
                        "paid_by": paid_by,
                        "amount": float(amount),
                        "description": description.strip(),
                        "category": category,
                        "included": included_people,
                        "timestamp": datetime.now().strftime("%Y-%m-%d"),
                    }
                    trip_collection.insert_one(expense)
                    st.success(f"🎉 Added ₹{amount:.2f} by {paid_by} under {category}")
                    st.rerun()
            else:
                st.warning("⚠️ Please enter all fields including a valid category and an amount greater than 0.")


# ---------- SUMMARY DATA ----------

if not expenses:
    st.info("No expenses added yet for this trip. Add your first expense above.")
    st.stop()

total, balances, person_spent, person_owes, category_spent = compute_balances(
    expenses, participants
)

df_exp = pd.DataFrame(expenses)
if not df_exp.empty and "amount" in df_exp.columns:
    df_exp["amount"] = df_exp["amount"].astype(float)


# ---------- TRIP HEADER METRICS ----------

st.markdown("---")
m1, m2, m3 = st.columns(3)
with m1:
    st.metric("Trip", selected_trip)
with m2:
    st.metric("Participants", len(participants))
with m3:
    st.metric("Total Spent", f"₹{total:.2f}")


# ---------- PER-PERSON SUMMARY ----------

with st.expander("👥 Per-person summary", expanded=True):
    summary_rows = []
    for p in participants:
        summary_rows.append(
            {
                "Participant": p,
                "Total paid (₹)": round(person_spent.get(p, 0.0), 2),
                "Fair share (₹)": round(person_owes.get(p, 0.0), 2),
                "Balance (₹)": round(balances.get(p, 0.0), 2),
            }
        )
    df_summary = pd.DataFrame(summary_rows)
    st.dataframe(df_summary, use_container_width=True)


# ---------- CATEGORY-WISE BREAKDOWN ----------

with st.expander("📊 Category-wise expense breakdown"):
    if category_spent and sum(category_spent.values()) > 0:
        df_cat = pd.DataFrame(
            [{"Category": cat, "Amount": amt} for cat, amt in category_spent.items() if amt > 0]
        )
        fig, ax = plt.subplots()
        ax.pie(df_cat["Amount"], labels=df_cat["Category"], autopct="%1.1f%%", startangle=90)
        ax.axis("equal")
        st.pyplot(fig)
        plt.close(fig)
    else:
        st.write("No category data yet.")


# ---------- DAY-WISE EXPENSE LOG ----------

with st.expander("🗓️ Day-wise expense log"):
    if not df_exp.empty:
        for date in sorted(df_exp["timestamp"].unique()):
            st.markdown(f"#### 📅 {date}")
            df_day = df_exp[df_exp["timestamp"] == date]
            for _, row in df_day.iterrows():
                included_str = ", ".join(row.get("included", []))
                st.write(
                    f"💸 `{row['paid_by']}` paid ₹{float(row['amount']):.2f} for "
                    f"*{row.get('description', '')}* [{row.get('category', '')}] "
                    f"(Split among: {included_str})"
                )

            # Day-wise pie chart
            cat_day = df_day.groupby("category")["amount"].sum().reset_index()
            cat_day = cat_day[cat_day["amount"] > 0]
            if not cat_day.empty and cat_day["amount"].sum() > 0:
                fig_day, ax_day = plt.subplots()
                ax_day.pie(
                    cat_day["amount"],
                    labels=cat_day["category"],
                    autopct="%1.1f%%",
                    startangle=90,
                )
                ax_day.axis("equal")
                st.pyplot(fig_day)
                plt.close(fig_day)
    else:
        st.write("No expenses to display yet.")


# ---------- NET BALANCES ----------

with st.expander("📋 Net balances by person", expanded=True):
    for p in participants:
        b = balances.get(p, 0.0)
        if b > 0:
            st.success(f"✅ {p}: +₹{b:.2f} (gets back)")
        elif b < 0:
            st.error(f"❌ {p}: -₹{-b:.2f} (owes)")
        else:
            st.info(f"💤 {p}: Settled (₹0.00)")


# ---------- WHO OWES WHOM (SETTLEMENTS) ----------

with st.expander("🔁 Optimized settlements (who owes whom)", expanded=True):
    transactions = optimize_settlements(balances)
    if transactions:
        for frm, to, amt in transactions:
            st.write(f"👉 **`{frm}`** owes **`{to}`** `₹{amt:.2f}`")
    else:
        st.success("Everyone is settled. No dues pending!")


# ---------- EDIT / DELETE EXPENSES ----------

with st.expander("✏️ Edit or delete expenses"):
    if df_exp.empty:
        st.write("No expenses to edit or delete.")
    else:
        exp_id_map = {row["_id"]: row for _, row in df_exp.iterrows()}

        def format_expense(exp_id):
            row = exp_id_map[exp_id]
            return (
                f"{row.get('timestamp', '')} | {row.get('paid_by', '')} "
                f"paid ₹{float(row.get('amount', 0)):.2f} for {row.get('description', '')} "
                f"[{row.get('category', '')}]"
            )

        selected_id = st.selectbox(
            "Select an expense to edit or delete",
            options=list(exp_id_map.keys()),
            format_func=format_expense,
            key="selected_expense_id",
        )
        selected_row = exp_id_map[selected_id]

        col_e1, col_e2 = st.columns(2)
        with col_e1:
            payer_idx = (
                participants.index(selected_row["paid_by"])
                if selected_row["paid_by"] in participants
                else 0
            )
            edit_paid_by = st.selectbox(
                "Paid by",
                participants,
                index=payer_idx,
                key=f"edit_payer_{selected_id}",
            )
            edit_amount = st.number_input(
                "Amount (₹)",
                value=float(selected_row["amount"]),
                min_value=0.01,
                step=100.0,
                key=f"edit_amt_{selected_id}",
            )
            edit_description = st.text_input(
                "Description",
                value=selected_row.get("description", ""),
                key=f"edit_desc_{selected_id}",
            )

        with col_e2:
            edit_category = st.text_input(
                "Category",
                value=selected_row.get("category", ""),
                key=f"edit_cat_{selected_id}",
            )
            current_inc = selected_row.get("included", participants) or participants
            valid_inc = [p for p in current_inc if p in participants]
            edit_included = st.multiselect(
                "Included in split",
                participants,
                default=valid_inc if valid_inc else participants,
                key=f"edit_inc_{selected_id}",
            )

        col_b1, col_b2 = st.columns(2)
        with col_b1:
            if st.button("💾 Save changes", key=f"save_{selected_id}", use_container_width=True):
                if not edit_included:
                    st.warning("At least one participant must be included in the split.")
                elif edit_amount <= 0:
                    st.warning("Amount must be greater than zero.")
                elif not edit_category.strip():
                    st.warning("Category cannot be empty.")
                else:
                    trip_collection.update_one(
                        {"_id": selected_id},
                        {
                            "$set": {
                                "paid_by": edit_paid_by,
                                "amount": float(edit_amount),
                                "description": edit_description.strip(),
                                "category": edit_category.strip(),
                                "included": edit_included,
                            }
                        },
                    )
                    st.success("Expense updated.")
                    st.rerun()

        with col_b2:
            if st.button("🗑️ Delete this expense", key=f"del_{selected_id}", use_container_width=True):
                trip_collection.delete_one({"_id": selected_id})
                st.success("Expense deleted.")
                st.rerun()


# ---------- EXPORT DATA ----------

with st.expander("⬇ Export data"):
    if df_exp.empty:
        st.write("No expenses to export.")
    else:
        export_df = df_exp.drop(columns=["_id", "__label__"], errors="ignore")
        csv_exp = export_df.to_csv(index=False).encode("utf-8")
        st.download_button(
            "Download expenses as CSV",
            data=csv_exp,
            file_name=f"{selected_trip}_expenses.csv",
            mime="text/csv",
            key="dl_expenses_csv",
        )

        csv_summary = df_summary.to_csv(index=False).encode("utf-8")
        st.download_button(
            "Download per-person summary as CSV",
            data=csv_summary,
            file_name=f"{selected_trip}_summary.csv",
            mime="text/csv",
            key="dl_summary_csv",
        )
