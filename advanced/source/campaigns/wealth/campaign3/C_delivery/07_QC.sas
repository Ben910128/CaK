/* FUND | fund exposure | C_delivery/07_QC.sas | 202611 */
/* QC must precede delivery. This script reports failures without auto-approval. */
proc sql;
 create table work.qc_rows as
 select cust_id,
        count(*) as copies,
        sum(holdout) as leaked_controls,
        sum(metric < &floor_amt.) as below_floor,
        sum(route='E' and email_ok ne 'Y') as email_breach,
        sum(route='S' and sms_ok ne 'Y') as sms_breach,
        sum(missing(region)) as missing_region,
        sum(missing(segment)) as missing_segment,
        sum(abs(metric-metric_wan*10000)>0.01) as unit_error
 from wrk.target
 group by cust_id;
quit;
data work.qc_flags;
 set work.qc_rows end=done;
 retain errors 0;
 length outcome $8;
 issues=sum(copies ne 1,
            leaked_controls,
            below_floor,
            email_breach,
            sms_breach,
            missing_region,
            missing_segment,
            unit_error);
 errors+issues;
 if issues then outcome='FAIL';
 else outcome='PASS';
 if done then call symputx('qc_errors',errors,'G');
run;
proc sql;
 create table wrk.qc_totals as
 select sum(recipients) as precount_rows,
        sum(customers) as expected_customers,
        sum(exposure) as expected_amount,
        sum(urgent+medium+standard) as classified
 from wrk.precount;
quit;
%put NOTE: failed checks &qc_errors.;
proc freq data=work.qc_flags;
 tables outcome / missing;
run;

/* Reconcile this step by outcome before downstream selection. */
proc sql;
 create table work.audit_07_qc as
 select outcome,
        count(*) as row_count,
        count(distinct cust_id) as unique_customers,
        sum(missing(issues)) as missing_measure,
        sum(issues) as total_measure,
        min(issues) as low_measure,
        max(issues) as high_measure,
        avg(issues) as avg_measure,
        std(issues) as sd_measure
 from work.qc_flags
 group by outcome
 order by outcome;
quit;
proc print data=work.audit_07_qc noobs;
 var outcome row_count unique_customers
     missing_measure total_measure
     low_measure high_measure avg_measure sd_measure;
 format total_measure avg_measure comma18.2;
 sum row_count missing_measure;
run;
