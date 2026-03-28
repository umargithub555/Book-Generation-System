# Book Generation System

Welcome to the Book Generation System project. This repository contains the components necessary to automate and manage the book generation process.

## Project Structure

- **`backend/`**: Contains the core Python backend logic and services (e.g., email services, main application).
- **`n8n_workflows/`**: Includes automated workflows defined in n8n (e.g., final compiler workflow).
- **`input/`**: Directory for source data and input files.
- **`output/`**: Directory where the generated results and compiled books are saved.
- **`supabase_schema.sql`**: The database schema definitions to be used with Supabase.

## Getting Started

1. Set up your environment variables by configuring the `.env` file.
2. Ensure you have the necessary dependencies installed for the `backend`.
3. Set up the database using the provided `supabase_schema.sql`.
4. Import the n8n workflows from the `n8n_workflows` directory to your n8n instance.

## Usage

Refer to the individual components (backend, n8n workflows) for specific execution steps.
