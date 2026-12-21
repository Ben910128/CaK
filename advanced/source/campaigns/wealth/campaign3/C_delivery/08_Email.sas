/* FUND | fund exposure | C_delivery/08_Email.sas | 202611 */
/* Preserve routing consent and do not export the raw financial measure. */
%let channel=EMAIL;
proc sql;
 create table work.email_queue as
 select cust_id,
        offer_id,
        region,
        segment,
        priority,
        metric,
        branch_id,
        email as destination,
        route,
        cats(offer_id,'_',put(cust_id,z12.),'_',"&channel.") as send_key
 from wrk.target
 where route='E'
 and email_ok='Y'
 and not missing(email)
 and holdout=0
 order by priority,metric desc,cust_id;
quit;
proc sort data=work.email_queue out=work.email_unique nodupkey;
 by send_key;
run;
proc sort data=work.email_unique out=work.email_sorted;
 by priority descending metric cust_id;
run;
data work.email_ready;
 set work.email_sorted;
 if _n_<=&cap.;
 keep cust_id destination offer_id send_key;
run;
proc sql;
 create table work.email_summary as
 select count(*) as rows_sent,
        count(distinct send_key) as unique_keys,
        sum(missing(destination)) as invalid
 from work.email_ready;
quit;
proc export data=work.email_ready
 outfile="&outdir./&batch._email.xlsx"
 dbms=xlsx replace;
 sheet='Recipients';
 putnames=yes;
run;
ods excel file="&outdir./&batch._audit.xlsx"
 options(sheet_name="Totals" frozen_headers='yes');
proc print data=work.email_summary noobs;
run;
ods excel close;

/* Reconcile this step by region before downstream selection. */
proc sql;
 create table work.audit_08_email as
 select region,
        count(*) as row_count,
        count(distinct cust_id) as unique_customers,
        sum(missing(metric)) as missing_measure,
        sum(metric) as total_measure,
        min(metric) as low_measure,
        max(metric) as high_measure,
        avg(metric) as avg_measure,
        std(metric) as sd_measure
 from work.email_queue
 group by region
 order by region;
quit;
proc print data=work.audit_08_email noobs;
 var region row_count unique_customers
     missing_measure total_measure
     low_measure high_measure avg_measure sd_measure;
 format total_measure avg_measure comma18.2;
 sum row_count missing_measure;
run;
