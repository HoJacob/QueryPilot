# QueryPilot-Requirements Document 

**Status:** Draft, Native prototyping  
**Author:** Jacob Ho  
**Version:** 0.1

## **1\. Purpose**

This document defines the functional and non-functional requirements of QueryPilot. These requirements are derived from the objectives, scope, and guiding principles established in the project intent document.

## **2\. System Scope**

The initial version of QueryPilot will focus on analyzing and optimizing read-only PostgreSQL   
SELECT queries within an isolated database environment.

The system will support query rewrites and index recommendations while preserving query correctness and validating performance improvements through controlled execution and benchmarking.

User-submitted queries that modify database state or produce unauthorized side effects are outside the scope of the initial release.

## **3\. Functional Requirements**

### **3.1 Query Submission and Input Validation**

#### **FR-001: Query Submission**

**Description:**   
The system shall allow users to submit a read-only PostgreSQL SELECT query for performance analysis and optimization.

**Rationale:**  
Query submission is the starting point for autonomous performance investigation and optimization. Preserving the original query establishes a consistent baseline for subsequent correctness validation and performance benchmarking. 

**Priority:** Must Have

**Acceptance Criteria:** 

- The system accepts non-empty SQL query submissions.  
- The system rejects empty or whitespace-only submissions and provides a descriptive error message.  
- The system preserves the original submitted query throughout the optimization process.  
- The system assigns a unique identifier to each optimization request.  
- The system associates the original query with its corresponding optimization request.  
- The system forwards non-empty submissions to the input validation stage.

**Traceability:** Project Intent-Automate the investigation of SQL performance bottlenecks. 

#### **FR-002: SQL Syntax Validation**

**Description:**   
The system shall validate the syntax of submitted SQL queries against PostgreSQL syntax before initiating the optimization workflow.

**Rationale:**  
Syntactically invalid queries cannot be reliably analyzed or executed. Early syntax validation prevents unnecessary agent operations and resource consumption.

**Priority:** Must Have

**Acceptance Criteria:** 

- The system recognizes syntactically valid PostgreSQL queries.  
- The system rejects syntactically invalid queries.  
- The system provides descriptive error messages identifying syntax errors.  
- The system prevents syntactically invalid queries from entering the optimization workflow.  
- The system performs syntax validation without executing the submitted query.

**Traceability:** Project Intent — Automate the investigation of SQL performance bottlenecks while maintaining system reliability.

#### **FR-003: SQL Safety and Scope Validation**

**Description:**

The system shall validate submitted queries against the supported read-only PostgreSQL SELECT query scope and established SQL safety policies.

**Rationale:**

Query optimization must not compromise database integrity, security, or resource availability. Syntactically valid SQL does not necessarily guarantee safe execution.

**Priority:** Must Have

**Acceptance Criteria:**

* The system accepts supported read-only PostgreSQL SELECT queries.  
* The system rejects unsupported statement types, including INSERT, UPDATE, DELETE, and user-submitted DDL statements.  
* The system rejects submissions containing multiple SQL statements.  
* The system rejects queries containing prohibited functions, data-modifying operations, or unauthorized side effects.  
* The system provides descriptive error messages explaining why a query was rejected.  
* The system prevents rejected queries from being executed or entering the optimization workflow.  
* The system applies equivalent safety validation to agent-generated SQL rewrite candidates.

**Traceability:** Project Intent — Safety before autonomy; reject unsafe optimization candidates.

#### FR-004: Database Environment Selection

**Description:**

The system shall associate each optimization request with an authorized, isolated PostgreSQL database environment and verify its availability before initiating the optimization workflow.

**Rationale:**

Database inspection, query execution, and optimization experiments require a consistent and controlled database environment. Isolation protects external databases and supports reproducible benchmarking.

**Priority:** Must Have

**Acceptance Criteria:**

* The system associates each optimization request with an authorized PostgreSQL database environment.  
* The system verifies database connectivity and availability before initiating analysis.  
* The system verifies that referenced database objects exist and are accessible.  
* The system rejects queries that cannot be resolved against the designated database schema.  
* The system ensures that database inspection, query execution, and benchmarking occur within the designated environment.  
* The system prevents access to unauthorized database environments.  
* The system reports database connectivity, accessibility, and query resolution failures.  
* The system initiates the optimization workflow only after all required input and environment validations have passed.

**Traceability:** Project Intent — Safety before autonomy; demonstrate reproducible performance improvements through controlled benchmarking.

