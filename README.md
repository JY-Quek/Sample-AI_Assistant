# 🤖 AI Assistant Desktop Application

A **standalone Windows desktop AI assistant** powered by **local LLMs**, featuring a **multi-agent architecture**, **Ollama integration**, and a **native Qt-based experience**. Designed for privacy-first, offline-capable workflows with a modern chat UI and persistent memory.

![AI Assistant Desktop Screenshot](./app_screenshot.png)

---

## 🚀 Unique Advantages

### 🔹 Ollama + OpenVINO (Future-Ready)

This project is designed to benefit from **Ollama + OpenVINO acceleration**, enabling optimized inference on Intel hardware as described here:

* [https://blog.openvino.ai/blog-posts/ollama-integrated-with-openvino-accelerating-deepseek-inference](https://blog.openvino.ai/blog-posts/ollama-integrated-with-openvino-accelerating-deepseek-inference)

### 🔹 Chainlit-Powered UI

* Streaming chat responses
* Clean, modern interface


## 🧑‍⚖️ Human-in-the-Loop (HITL)

* Smart clarification when user queries are ambiguous
* Configurable confidence thresholds before agent execution
* Designed for safe, explainable AI workflows

---

## 🖥️ Native Desktop Experience

* Windows system tray integration
* Runs silently in the background
* Ideal for always-on personal or enterprise assistants

---

## 💾 Persistent Chat History
* Lightweight **SQLite** database

---

## 🛠️ Installation

### 1️⃣ Clone the Repository

```bash
git clone https://github.com/Sample-AI_Assistant/Sample-AI_Assistant.git
cd Sample-AI_Assistant
```

### 2️⃣ Create & Activate Virtual Environment

```bash
python -m venv venv
venv\Scripts\activate
```

### 3️⃣ Install Dependencies

```bash
pip install -r requirements.txt
```

### 4️⃣ Install Ollama

* Download from: [https://ollama.com](https://ollama.com)
* Run the installer
* Start the Ollama service:

```bash
ollama serve
```

### 5️⃣ Download a Model

```bash
ollama pull qwen3:0.6b
```

> You can switch to any other supported Ollama model as needed.

### 6️⃣ Run the Application

```bash
python main.py
```

---

## 🗺️ Roadmap / TODO

* Fix PyInstaller issues and enable GitHub Actions release pipeline
* Inno Setup installer (bundle Ollama with the application)
* Expanded testing across different Windows environments
* OpenVINO-accelerated inference support
* Implement MCP for each of the agents

