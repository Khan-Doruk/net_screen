# NetScreen – Literature review (related work)

Draft for the final report. Each entry says what the work did and how NetScreen differs.

## 1. Classifying encrypted traffic from sizes and timing

| # | Work | What they did | How NetScreen differs |
|---|------|---------------|-----------------------|
| 1 | Draper-Gil, Lashkari, Mamun, Ghorbani, *Characterization of Encrypted and VPN Traffic Using Time-related Features*, ICISSP 2016 | Built the ISCX VPN-nonVPN dataset; classified traffic type (browsing, streaming, chat, VoIP…) with C4.5 / k-NN on time-related flow features, with and without VPN. | We classify the *app* (not the category), on our own multi-phone captures, in 10-s windows, and compare against DNS/SNI baselines. |
| 2 | Taylor, Spolaor, Conti, Martinovic, *AppScanner*, IEEE EuroS&P 2016; extended in IEEE TIFS 13(1), 2018 | Fingerprinted Android apps from packet size/direction statistics with Random Forest / SVM; showed accuracy drops across devices, app versions and time. | Same family of features and model (RF), but we add encrypted DNS and VPN conditions and a leave-one-phone-out test across iPhone and Android. |
| 3 | Anderson & McGrew, *Identifying Encrypted Malware Traffic with Contextual Flow Data*, ACM AISec 2016 (basis of Cisco ETA) | Combined packet lengths/timing with DNS and TLS metadata to detect malware in encrypted traffic. | Shows metadata (DNS, TLS) is a strong signal; we measure exactly how much of that signal is lost under DoH and VPN. |
| 4 | Schuster, Shmatikov, Tromer, *Beauty and the Burst*, USENIX Security 2017 | Identified which video is playing from MPEG-DASH burst patterns with a CNN (Netflix, YouTube, Amazon, Vimeo). | Motivates our burst and bytes-per-second features; we stop at the app level. |

## 2. Deep learning approaches

| # | Work | What they did | How NetScreen differs |
|---|------|---------------|-----------------------|
| 5 | Wang, Zhu, Wang, Zeng, Yang, *End-to-end encrypted traffic classification with one-dimensional CNNs*, IEEE ISI 2017 | 1D-CNN on raw bytes of ISCX VPN-nonVPN. | We use hand-made size/timing features and RF: a few thousand windows is too little data for a CNN, and features are explainable. |
| 6 | Lotfollahi et al., *Deep Packet*, Soft Computing 24, 2020 (arXiv 1709.02656) | Stacked autoencoder + CNN on single packets of ISCX VPN-nonVPN; recall 0.98 (apps), 0.94 (categories). | Per-packet payload models can learn dataset artefacts; we never look at payload or headers beyond size/time/direction. |
| 7 | Shapira & Shavitt, *FlowPic*, IEEE INFOCOM Workshops 2019; IEEE TNSM 2021 | Turned each flow into a 2D size-vs-time histogram and classified with a CNN, including VPN and Tor. | Our window features are a compact version of the same size-time picture; a FlowPic-style CNN is a natural future step. |
| 8 | Sirinam, Imani, Juarez, Wright, *Deep Fingerprinting*, ACM CCS 2018 | CNN website fingerprinting over Tor, 98 % on undefended traffic. | Shows tunnelled traffic (like our VPN case) still leaks identity through sizes and timing. |

## 3. Surveys and methodology

| # | Work | Relevance |
|---|------|-----------|
| 9 | Rezaei & Liu, *Deep Learning for Encrypted Traffic Classification: An Overview*, IEEE Communications Magazine 2019 | Points out the lack of public, current datasets; supports building our own. |
| 10 | Shen et al., *Machine Learning-Powered Encrypted Network Traffic Analysis: A Comprehensive Survey*, IEEE COMST 25(1), 2023 | Collection → representation → method → evaluation workflow we follow. |
| 11 | Jacobs et al., *AI/ML for Network Security: The Emperor has no Clothes*, ACM CCS 2022 | Shows many traffic models learn shortcuts and fail out of distribution. Supports our session-grouped CV and cross-phone test instead of random splits. |
| 12 | Probst, Wright, Boulesteix, *Hyperparameters and tuning strategies for random forest*, WIREs DMKD 2019 | RF is among the least tuning-sensitive models; defaults (many trees, √p features) are usually close to tuned. Justifies running untuned RF first, with nested CV as the follow-up. |

## 4. Encrypted DNS, QUIC and SNI hiding

| # | Work | Relevance |
|---|------|-----------|
| 13 | RFC 8484, *DNS Queries over HTTPS (DoH)*, 2018 | Our "doh" condition; explains why the DNS baseline drops to 0.16. |
| 14 | RFC 9000, *QUIC*, 2021 | Much of YouTube/Instagram traffic is QUIC; NFStream still reads its SNI. |
| 15 | RFC 9849, *TLS Encrypted Client Hello*, 2026 | Hides SNI as well. Once deployed, the SNI baseline will fail like DNS does under DoH, leaving size/timing ML as the remaining signal. |
| 16 | Vekshin, Hynek, Čejka, *DoH Insight: Detecting DNS over HTTPS by Machine Learning*, ARES 2020 | Shows DoH itself is detectable from flow statistics; complementary to our question (which app, not whether DoH is used). |

## 5. Our position

Most prior work uses public lab datasets (ISCX), classifies whole flows, and reports one condition at a time. NetScreen:

- records its own data on five phones (iPhone and Android) for six apps,
- classifies 10-second windows, which is closer to live monitoring,
- compares three detectors (DNS, SNI, ML) under plain, encrypted DNS and VPN on the same sessions,
- reports that ML trained only on plain traffic falls to about 0.26–0.30 under VPN but reaches 0.67–0.71 once VPN sessions are in training, while DNS and SNI drop to 0.14.

Report notes: Doruk's "doh" sessions used Android Private DNS, which is DoT (RFC 7858), not DoH. Doruk's VPN app excluded YouTube.
