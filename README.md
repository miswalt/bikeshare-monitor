# 🚲 Bay Wheels — Live Dashboard (Streamlit)

A live, real-time dashboard for Bay Wheels bikeshare, powered by **Lyft’s GBFS feed** and displayed using **Streamlit + PyDeck**.

The app displays:

- ✔️ Docked classic bikes  
- ✔️ Docked e-bikes  
- ✔️ Free-floating hybrid/e-bikes  
- ✔️ Station utilization (purple → red ramp)  
- ✔️ E-bike share (red → green ramp)  
- ✔️ Auto-refresh  
- ✔️ Quick-zoom to SF, Oakland, San Jose  

## 🚀 Run Locally

```bash
pip install -r requirements.txt
streamlit run app.py
