import os, re, time, statistics
from datetime import datetime
from typing import Any

import pandas as pd
import requests
import streamlit as st

st.set_page_config(page_title="Underpriced Item Finder 2.0", page_icon="🔎", layout="wide")
st.title("🔎 Underpriced Item Finder 2.0")
st.caption("Retail-price scanner + resale-market valuation using completed-sale records you supply.")

DEFAULT_QUERIES = [
    "cordless drill", "impact driver", "power tool combo kit", "laptop", "graphics card",
    "camera lens", "mirrorless camera", "smartphone", "tablet", "gaming console",
    "sneakers", "wristwatch", "LEGO set", "trading cards", "video game",
    "golf clubs", "bicycle", "musical instrument", "robot vacuum", "espresso machine",
    "air fryer", "lawn mower", "pressure washer", "car parts", "industrial equipment",
    "furniture", "small appliance", "outdoor equipment", "collectible", "computer monitor"
]

def tokens(s: str) -> set[str]:
    stop = {"the","and","for","with","new","used","lot","of","in","on","to","a","an"}
    return {w for w in re.findall(r"[a-z0-9]+", str(s).lower()) if len(w)>1 and w not in stop}

def sim(a: str, b: str) -> float:
    x, y = tokens(a), tokens(b)
    return len(x & y) / max(1, len(x | y))

def serp_shopping(query: str, api_key: str, location: str) -> list[dict]:
    r = requests.get("https://serpapi.com/search.json", params={
        "engine":"google_shopping", "q":query, "location":location,
        "gl":"us", "hl":"en", "api_key":api_key
    }, timeout=40)
    r.raise_for_status()
    data = r.json()
    if data.get("error"):
        raise RuntimeError(data["error"])
    out=[]
    for x in data.get("shopping_results", []):
        p=x.get("extracted_price")
        if p is None:
            raw=str(x.get("price",""))
            m=re.search(r"[\d,]+(?:\.\d{1,2})?", raw)
            p=float(m.group(0).replace(",","")) if m else None
        if p is None: continue
        out.append({
            "source_type":"Retail", "query":query, "title":x.get("title",""),
            "price":float(p), "merchant":x.get("source",""),
            "url":x.get("link") or x.get("product_link",""),
            "condition":x.get("second_hand_condition","New"),
            "delivery":x.get("delivery","")
        })
    return out

def ebay_token(client_id: str, client_secret: str) -> str:
    import base64
    auth=base64.b64encode(f"{client_id}:{client_secret}".encode()).decode()
    r=requests.post("https://api.ebay.com/identity/v1/oauth2/token",
        headers={"Authorization":f"Basic {auth}","Content-Type":"application/x-www-form-urlencoded"},
        data={"grant_type":"client_credentials","scope":"https://api.ebay.com/oauth/api_scope"}, timeout=25)
    r.raise_for_status()
    return r.json()["access_token"]

def ebay_active(query: str, token: str, limit: int) -> list[dict]:
    r=requests.get("https://api.ebay.com/buy/browse/v1/item_summary/search",
        headers={"Authorization":f"Bearer {token}","X-EBAY-C-MARKETPLACE-ID":"EBAY_US"},
        params={"q":query,"limit":min(limit,200),"sort":"newlyListed",
                "filter":"buyingOptions:{FIXED_PRICE},priceCurrency:USD"}, timeout=35)
    r.raise_for_status()
    out=[]
    for x in r.json().get("itemSummaries",[]):
        try: p=float(x.get("price",{}).get("value"))
        except (TypeError,ValueError): continue
        ship=0.0
        for opt in x.get("shippingOptions",[]) or []:
            try: ship=float(opt.get("shippingCost",{}).get("value",0)); break
            except (TypeError,ValueError): pass
        out.append({"source_type":"Marketplace","query":query,"title":x.get("title",""),
            "price":p,"merchant":(x.get("seller") or {}).get("username","eBay seller"),
            "url":x.get("itemWebUrl",""),"condition":x.get("condition","Unknown"),
            "shipping":ship})
    return out

def load_sales(upload) -> pd.DataFrame:
    if upload is None: return pd.DataFrame(columns=["title","sold_price","condition","sold_date","source","url"])
    df=pd.read_csv(upload)
    required={"title","sold_price"}
    if not required.issubset(set(df.columns)):
        raise ValueError("Sales CSV must contain at least: title, sold_price. Optional: condition, sold_date, source, url.")
    df["sold_price"]=pd.to_numeric(df["sold_price"],errors="coerce")
    df=df.dropna(subset=["title","sold_price"])
    if "condition" not in df: df["condition"]="Unknown"
    if "sold_date" not in df: df["sold_date"]=""
    if "source" not in df: df["source"]="Imported completed sale"
    if "url" not in df: df["url"]=""
    return df

def sold_comps(title: str, sales: pd.DataFrame, condition: str, threshold: float=0.20):
    if sales.empty: return None, 0, []
    scored=[]
    for _,row in sales.iterrows():
        score=sim(title,row["title"])
        if score>=threshold:
            sold_cond=str(row.get("condition","Unknown")).lower()
            cand_cond=str(condition).lower()
            # Avoid confidently mixing new and used; exact condition class is a soft match.
            if cand_cond and cand_cond not in ("unknown","not stated","") and sold_cond not in ("unknown","",cand_cond):
                score*=0.75
            scored.append((float(row["sold_price"]),score,row))
    if not scored: return None,0,[]
    # Use only strongest matches; median dampens one-off high/low sales.
    scored.sort(key=lambda z:z[1],reverse=True)
    best=scored[:30]
    if len(best)<3: return None,len(best),[]
    prices=[x[0] for x in best]
    med=statistics.median(prices)
    # Basic robust outlier trim around median.
    mad=statistics.median([abs(p-med) for p in prices])
    if mad>0:
        filtered=[p for p in prices if abs(p-med)<=3*1.4826*mad]
        if len(filtered)>=3: prices=filtered
    med=statistics.median(prices)
    sample=[{"sold_price":x[0],"title":str(x[2]["title"]),"condition":str(x[2]["condition"]),
             "sold_date":str(x[2]["sold_date"]),"source":str(x[2]["source"]),"url":str(x[2]["url"])} for x in best]
    return med,len(prices),sample

st.sidebar.header("Scan settings")
serp_key=st.sidebar.text_input("SerpApi key (retail search)",value=os.getenv("SERPAPI_KEY",""),type="password")
ebay_id=st.sidebar.text_input("eBay Client ID (optional)",value=os.getenv("EBAY_CLIENT_ID",""),type="password")
ebay_secret=st.sidebar.text_input("eBay Client Secret (optional)",value=os.getenv("EBAY_CLIENT_SECRET",""),type="password")
location=st.sidebar.text_input("Retail search location","Philadelphia, Pennsylvania")
terms=st.sidebar.text_area("Search terms (one per line)","\n".join(DEFAULT_QUERIES),height=270)
limit=st.sidebar.slider("Results per search",10,50,20,5)
threshold=st.sidebar.slider("Minimum discount vs sold median",10,80,35,5)/100
fee=st.sidebar.slider("Resale marketplace fee estimate",0,25,13)/100
shipping=st.sidebar.number_input("Estimated outbound shipping / handling ($)",0.0,500.0,15.0,1.0)
st.sidebar.caption("Retail search uses Google Shopping results via SerpApi. eBay active listings require eBay production API credentials.")

st.subheader("Completed-sale data")
st.write("Upload a CSV exported from a completed-sales research source (for example, eBay Seller Hub Product Research/Terapeak). This is what lets the scanner estimate what buyers actually paid.")
sample_csv="title,sold_price,condition,sold_date,source,url\nExample cordless drill kit,89.99,Used,2026-12-01,eBay completed sale,https://example.com\n"
st.download_button("Download sample sold-sales CSV",sample_csv,"sold_sales_template.csv","text/csv")
sales_file=st.file_uploader("Upload completed-sales CSV",type=["csv"])
try:
    sales=load_sales(sales_file)
    st.success(f"Loaded {len(sales)} completed-sale records.") if len(sales) else st.warning("No completed-sale records loaded yet. Without these, the app will show retail/marketplace prices but will not claim a verified resale value.")
except Exception as e:
    st.error(str(e)); sales=pd.DataFrame(columns=["title","sold_price","condition","sold_date","source","url"])

scan=st.button("Scan retail + marketplace listings",type="primary")
if scan:
    queries=[q.strip() for q in terms.splitlines() if q.strip()]
    if not queries: st.error("Enter at least one search term."); st.stop()
    if not serp_key: st.error("Enter a SerpApi key to search retail prices."); st.stop()
    if not len(sales): st.error("Upload completed-sales data first. The tool deliberately won't invent a resale value from active asking prices."); st.stop()
    token=None
    if ebay_id and ebay_secret:
        try: token=ebay_token(ebay_id,ebay_secret)
        except Exception as e: st.warning(f"eBay authentication failed; continuing with retail search only. {e}")
    all_items=[]
    prog=st.progress(0); status=st.empty()
    try:
        for i,q in enumerate(queries):
            status.write(f"Searching **{q}** ({i+1}/{len(queries)})")
            all_items.extend(serp_shopping(q,serp_key,location))
            if token: all_items.extend(ebay_active(q,token,limit))
            prog.progress((i+1)/len(queries))
            time.sleep(0.15)
        deals=[]
        for item in all_items:
            cond=item.get("condition","Unknown")
            median,count,examples=sold_comps(item["title"],sales,cond)
            if median is None or median<=0: continue
            buy_cost=item["price"]+item.get("shipping",0)
            net=median*(1-fee)-shipping
            profit=net-buy_cost
            disc=(median-buy_cost)/median
            if disc>=threshold and profit>0:
                deals.append({**item,"sold_median":round(median,2),"sold_comp_count":count,
                    "discount":disc,"estimated_net_profit":round(profit,2),"sold_examples":examples})
        deals.sort(key=lambda x:(x["estimated_net_profit"],x["discount"]),reverse=True)
        st.session_state["deals"]=deals
        st.session_state["scan_at"]=datetime.now().strftime("%Y-%m-%d %H:%M")
        status.success(f"Scan finished: {len(deals)} candidates with completed-sale matches.")
    except Exception as e:
        st.error(f"Scan failed: {e}")

deals=st.session_state.get("deals",[])
if deals:
    st.subheader(f"Potential opportunities · {st.session_state.get('scan_at','')}")
    st.caption("The sold median is based on your uploaded transaction records and approximate title/condition matching. Review the individual comps before purchasing.")
    rows=[]
    for d in deals:
        rows.append({"Type":d["source_type"],"Search":d["query"],"Item":d["title"],"Price":d["price"],
            "Seller / store":d["merchant"],"Sold median":d["sold_median"],"Sold matches":d["sold_comp_count"],
            "Discount":f'{d["discount"]:.0%}',"Est. net profit":d["estimated_net_profit"],
            "Condition":d.get("condition",""),"Listing":d["url"]})
    df=pd.DataFrame(rows)
    st.dataframe(df,use_container_width=True,hide_index=True,
        column_config={"Listing":st.column_config.LinkColumn("Open listing")})
    st.download_button("Download deal results CSV",df.to_csv(index=False).encode(),"underpriced_deals_v2.csv","text/csv")
    st.markdown("### Completed-sale evidence")
    for i,d in enumerate(deals[:10]):
        with st.expander(f'{d["title"]} · sold median ${d["sold_median"]:.2f} · {d["sold_comp_count"]} matches'):
            st.write(f'Candidate listing: [{d["merchant"]}]({d["url"]})')
            st.write("Best matching completed-sale records:")
            st.dataframe(pd.DataFrame(d["sold_examples"]),use_container_width=True,hide_index=True)
else:
    st.markdown("### How this version values an item")
    st.markdown("""
- **Retail offers:** Google Shopping surfaces offers from many retailers, including product price, store, and link.
- **Marketplace offers:** Optional eBay Browse API scan finds newly listed fixed-price listings.
- **Actual resale evidence:** Completed-sale CSV records are matched to candidate listings. The app uses a median of close title matches and shows the underlying sample.
- **Profit:** Sold median minus estimated platform fees, outbound shipping, purchase price, and listing shipping.
""")
    st.warning("No deal is considered verified until it has enough close completed-sale matches. Exact model, size, variant, condition, completeness, and authenticity still need human review.")
