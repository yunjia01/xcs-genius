# XCS Genius 🧪

**eXtreme Curve System Genius** - An intelligent chemical molecule database management system powered by LLM.

[![Python 3.8+](https://img.shields.io/badge/python-3.8+-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.104.1-009688.svg)](https://fastapi.tiangolo.com)

## 🌟 Features

### Core Capabilities
- **🤖 LLM-Powered Agent**: Natural language interaction for database operations
- **🔬 SMILES Support**: Full chemical structure query and validation using RDKit
- **📊 Data Visualization**: Molecular structure rendering and data tables
- **🔒 Data Protection**: Advanced SMILES tokenization and privacy protection
- **📎 File Management**: Multi-field file attachment with NFS support
- **🔄 Dual-Channel Output**: Separate data streams for LLM and frontend

### Advanced Features
- **Fuzzy Similarity Search**: Tanimoto similarity with Morgan fingerprints
- **CDXML Import**: Direct chemical structure file import
- **Excel Batch Operations**: Bulk insert from Excel spreadsheets
- **Two-Phase Confirmation**: Safe update/delete operations
- **Session Isolation**: Project-based file management
- **Smart File Archiving**: Automatic file organization

---

## 📋 Table of Contents

- [Quick Start](#-quick-start)
- [Installation](#-installation)
- [Configuration](#️-configuration)
- [Usage](#-usage)
- [API Reference](#-api-reference)
- [Architecture](#-architecture)
- [Development](#-development)
- [Contributing](#-contributing)
- [License](#-license)

---

## 🚀 Quick Start

### Prerequisites

- Python 3.8 or higher
- OpenAI-compatible API key
- (Optional) NFS mount for shared file storage

### Installation

```bash
# Clone the repository
git clone git@github.com:yunjia01/xcs-genius.git
cd xcs-genius

# Create virtual environment
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt
```

### Configuration

```bash
# Copy environment template
cp .env.example .env

# Edit .env with your configuration
nano .env
```

**Minimal configuration required:**
```env
OPENAI_API_KEY=your-api-key-here
OPENAI_BASE_URL=https://api.openai.com/v1
OPENAI_MODEL_NAME=gpt-4
```

### Run the Server

```bash
# Start the server
python -m xcs_genius.server

# Server will be available at http://localhost:8000
```

### Test the API

```bash
# Using curl
curl -X POST http://localhost:8000/api/chat/xcurve \\
  -H "Content-Type: application/json" \\
  -d '{
    "messages": [{"role": "user", "content": "查询CCO"}],
    "context_link": "/data"
  }'
```

---

## 📦 Installation

### Option 1: From Source

```bash
git clone git@github.com:yunjia01/xcs-genius.git
cd xcs-genius
pip install -r requirements.txt
```

### Option 2: Using Docker (Coming Soon)

```bash
docker pull your-org/xcs-genius:latest
docker run -p 8000:8000 your-org/xcs-genius
```

---

## ⚙️ Configuration

### Environment Variables

| Variable | Description | Default | Required |
|---|---|---|---|
| `OPENAI_API_KEY` | OpenAI API key | - | ✅ |
| `OPENAI_BASE_URL` | API endpoint URL | `https://api.openai.com/v1` | ✅ |
| `OPENAI_MODEL_NAME` | Model name | `gpt-4` | ✅ |
| `DB_PATH` | Database file path | `data/xcs_genius.db` | ❌ |
| `API_PORT` | Server port | `8000` | ❌ |
| `API_HOST` | Server bind address | `0.0.0.0` | ❌ |
| `LOG_LEVEL` | Logging level | `INFO` | ❌ |

### Database Schema

XCS Genius uses SQLite for data storage. The default table `quotation_records` includes:

**Core Fields:**
- `id` - Auto-generated serial number (e.g., `202602130001`)
- `smiles` - Chemical structure (SMILES format)
- `canonical_smiles` - Standardized SMILES
- `requester` - Customer/requester name
- `applicant` - Quote applicant name
- `quoter` - Quoter name
- `quotation_amount` - Quote amount
- `is_deal` - Deal status (0/1)
- `application_time` - Application timestamp

**File Fields:**
- `quotation_files` - Quote documents (JSON array)
- `qc_files` - QC data files (JSON array)
- `final_report_files` - Final reports (JSON array)
- `other_files` - Other attachments (JSON array)

---

## 💻 Usage

### Basic Operations

#### 1. Query Records

**Natural language:**
```
查询CCO的报价
```

**What happens:**
- LLM receives tokenized SMILES: `SMILES_a3f8e91c`
- System performs similarity search (Tanimoto >= 0.2)
- Returns formatted table with visualization

#### 2. Insert Record

**Natural language:**
```
插入报价：CCO，客户张三，申请人李四，报价金额10000，已成单
```

**Features:**
- Automatic SMILES validation and canonicalization
- Duplicate detection based on canonical SMILES
- Two-phase confirmation for safety

#### 3. Update Record

**Natural language:**
```
更新记录202602130001的报价金额为15000
```

**Features:**
- Preview before execution
- Field-level update tracking
- File append mode for attachments

#### 4. Delete Record

**Natural language:**
```
删除记录202602130001
```

**Features:**
- Two-phase confirmation required
- Preview of records to be deleted
- Transaction rollback on failure

#### 5. File Operations

**Upload and attach:**
```
将报价1.pdf添加到记录202602130001
```

**Clear field:**
```
删除记录202602130001的报价文件
```

**Features:**
- Multi-file support per record
- Automatic file archiving
- NFS-based shared storage
- UUID suffix handling

### Advanced Features

#### CDXML Import

```
查询test.cdxml
```

- Extracts SMILES from ChemDraw files
- Batch query for multiple structures
- Automatic structure validation

#### Excel Batch Import

```
从quotation_data.xlsx批量导入
```

- Maps Excel columns to database fields
- Validates all data before import
- Rollback on any error

#### SMILES Protection

- **Input Masking**: User SMILES → Token
- **Tool Unmasking**: Token → Real SMILES for operations
- **Output Filtering**: Real SMILES hidden from LLM
- **History Cleaning**: Historical SMILES tokenized

---

## 🔌 API Reference

### Main Endpoint

**POST** `/api/chat/xcurve`

Handles all user interactions with the system.

**Request Body:**
```json
{
  "messages": [
    {"role": "user", "content": "查询CCO"},
    {"role": "agent", "content": "找到3条记录..."}
  ],
  "context_link": "/opt/nfs-share/projects/uuid-123",
  "workflow_id": "optional-workflow-id",
  "parent_message_id": "optional-parent-msg-id"
}
```

**Response (Server-Sent Events):**
```
event: agent
data: {"type": "text", "content": "查询结果："}

event: agent
data: {"type": "data", "content": {"data_type": "table", ...}}

event: done
data: {"status": "completed"}
```

### File Download

**GET** `/api/download/{filename}`

Downloads attached files.

**Query Parameters:**
- `context_link`: Session context path
- `record_id`: (Optional) Record ID for global files

---

## 🏗️ Architecture

### System Architecture

```
┌─────────────┐
│   Frontend  │
│  (XCurve)   │
└──────┬──────┘
       │ HTTP/SSE
       ↓
┌─────────────────┐
│    Gateway      │
│ (YOUR_GATEWAY_IP) │
└──────┬──────────┘
       │ Transform
       ↓
┌──────────────────┐      ┌──────────────┐
│   XCS Genius     │◄────►│  NFS Share   │
│   Backend API    │      │ /opt/nfs-... │
└────────┬─────────┘      └──────────────┘
         │
    ┌────┴────┬────────┐
    ↓         ↓        ↓
┌────────┐ ┌────────┐ ┌─────────┐
│ Agent  │ │  Core  │ │ Storage │
│ Module │ │ Tools  │ │ SQLite  │
└────────┘ └────────┘ └─────────┘
```

### Module Structure

```
XCS_Genius/
├── xcs_genius/
│   ├── __init__.py
│   ├── server.py           # FastAPI application
│   ├── config.py           # Configuration management
│   ├── schema_registry.py  # Database schemas & System Prompt
│   ├── core/               # Core business logic
│   │   ├── tools.py        # Database operations
│   │   ├── protected_tools.py    # SMILES protection layer
│   │   ├── smiles_protector.py   # Token management
│   │   ├── smiles_utils.py       # RDKit operations
│   │   ├── result_interceptor.py # Dual-channel output
│   │   ├── file_operations.py    # File management
│   │   └── ...
│   ├── agent/              # LLM agent
│   │   └── quotation_agent.py
│   ├── api/                # API handlers
│   │   ├── handler.py      # Request processing
│   │   └── stream_handler.py  # SSE streaming
│   └── skills/             # Agent skills (optional)
├── data/                   # Database files
├── logs/                   # Application logs
├── docs/                   # Documentation
├── scripts/                # Utility scripts
├── tests/                  # Test suite
├── requirements.txt
├── .env.example
├── .gitignore
├── README.md
└── LICENSE
```

### Key Components

#### 1. SMILES Protection System

**3-Layer Architecture:**
```
User Input "CCO"
    ↓ mask_input()
LLM sees "SMILES_a3f8e91c"
    ↓ unmask_for_tools()
Tool receives {"original": "CCO", "canonical": "CCO"}
    ↓ Operations
Frontend sees real SMILES ✅
LLM sees summary only ✅
```

#### 2. File Management

**Lifecycle:**
1. **Upload**: Frontend → Session directory (`/projects/uuid/`)
2. **Insert**: Database stores filename only
3. **Archive**: Copy to global directory (`/attachments/record_id/`)
4. **Access**: Smart lookup (global → session → VAST paths)

#### 3. Dual-Channel Output

**Separate Streams:**
- **User Channel**: Full data (XCurve components, tables, files)
- **LLM Channel**: Filtered summaries (no SMILES, simplified)

---

## 🛠️ Development

### Project Setup

```bash
# Clone and enter directory
git clone git@github.com:yunjia01/xcs-genius.git
cd xcs-genius

# Create virtual environment
python -m venv venv
source venv/bin/activate

# Install in development mode
pip install -e .
pip install -r requirements.txt

# Run tests
pytest tests/
```

### Code Style

```bash
# Format code
black xcs_genius/

# Lint
pylint xcs_genius/

# Type checking
mypy xcs_genius/
```

### Running Tests

```bash
# All tests
pytest

# With coverage
pytest --cov=xcs_genius

# Specific test
pytest tests/test_smiles_protector.py
```

---

## 📚 Documentation

Full documentation is available in the `docs/` directory:

- [Installation Guide](docs/installation.md)
- [Configuration Guide](docs/configuration.md)
- [API Documentation](docs/api.md)
- [Architecture Overview](docs/architecture.md)
- [Development Guide](docs/development.md)
- [Deployment Guide](docs/deployment.md)

---

## 🤝 Contributing

We welcome contributions! Please see our [Contributing Guide](CONTRIBUTING.md) for details.

### Quick Contribution Steps

1. Fork the repository
2. Create your feature branch (`git checkout -b feature/AmazingFeature`)
3. Commit your changes (`git commit -m 'Add some AmazingFeature'`)
4. Push to the branch (`git push origin feature/AmazingFeature`)
5. Open a Pull Request

---

## 📄 License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.

---

## 🙏 Acknowledgments

- **AgentScope**: LLM agent framework
- **RDKit**: Chemistry toolkit
- **FastAPI**: Web framework
- **XCurve**: Frontend integration

---

## 📧 Contact

- **Project Link**: [https://github.com/yunjia01/xcs-genius](https://github.com/yunjia01/xcs-genius)
- **Issues**: [https://github.com/yunjia01/xcs-genius/issues](https://github.com/yunjia01/xcs-genius/issues)

---

## 🗺️ Roadmap

- [ ] Docker support
- [ ] PostgreSQL backend
- [ ] Multi-user authentication
- [ ] Distributed deployment
- [ ] API rate limiting
- [ ] Comprehensive monitoring
- [ ] Web UI dashboard

---

Made with ❤️ by XCurve Team
