# NEXUS AI: Project Overview

Status: Phase 1 (development foundation). No business features exist yet.

## The business problem

A small business usually has its data in spreadsheets and billing software exports. The owner can see what was sold, but struggles to answer:

- Which products earn the money, and which are slowing down?
- What will run out in the next few weeks?
- How much should I reorder, and when?
- What does my supplier agreement or return policy actually say?

Without answers they either **run out of stock** (lost sales) or **overstock** (cash stuck on shelves). Traditional BI tools assume someone on staff can model data and build dashboards. Most small businesses have no such person.

NEXUS AI turns a spreadsheet upload into dashboards, forecasts and reorder advice, explained in plain language.

## Target customer

**Primary:** owner or operations manager of a small or medium-sized retail business (for example 1 to 100 staff, 50 to 5,000 products) who exports sales and stock as CSV. Distribution businesses are a future expansion.

The focus is sales, inventory, revenue, suppliers and demand forecasting. Security and data privacy are core product requirements.

This is an assumption, not a researched fact. Before treating NEXUS AI as a startup, interview a few such businesses to check that the problem and the CSV workflow match how they work.

**Not targeted:** large enterprises, real-time point-of-sale processing, accounting or tax compliance.

## Primary MVP use case

> "I upload my sales and stock files. NEXUS shows how the business is doing and tells me which products to reorder before they run out."

1. Sign up, create an organization and protect the account with MFA.
2. Upload a sales CSV and an inventory CSV.
3. Map file columns to NEXUS fields and fix reported errors.
4. View revenue, top products and stock levels.
5. Run a demand forecast.
6. Read a reorder list with the numbers behind each suggestion.

## One principle that shapes everything

**Code calculates. The AI explains.**

Language models can produce confident, wrong arithmetic. So every number (revenue, growth, forecast, reorder quantity) comes from SQL, Pandas or a trained model that we can test. The LLM only chooses which approved tool to call and writes the explanation.

## Glossary

| Term | Plain meaning |
|---|---|
| LLM | A model that reads and writes text (here: run locally by Ollama) |
| Embedding | A list of numbers representing the meaning of a text, so similar texts get similar numbers |
| RAG | "Retrieval-augmented generation": find relevant passages first, then let the LLM answer from them |
| Agent | An LLM that can choose and call tools over several steps |
| LangGraph | A library that defines an agent's steps as a graph, and can pause and resume it |
| Tenant | One customer organization, whose data must be invisible to all others |
