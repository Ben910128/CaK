/* FUND | fund exposure | C_delivery/09_SMS.sas | 202611 */
/* Preserve routing consent and do not export the raw financial measure. */
%let channel=SMS;
proc sql;
 create table work.sms_queue as
 select cust_id,
        offer_id,
        region,
        segment,
        priority,
        metric,
        branch_id,
        mobile as destination,
        route,
        cats(offer_id,'_',put(cust_id,z12.),'_',"&channel.") as send_key
 from wrk.target
 where route='S'
 and sms_ok='Y'
 and not missing(mobile)
 and holdout=0
 order by priority,metric desc,cust_id;
quit;
proc sort data=work.sms_queue out=work.sms_unique nodupkey;
 by send_key;
run;
proc sort data=work.sms_unique out=work.sms_sorted;
 by priority descending metric cust_id;
run;
data work.sms_ready;
 set work.sms_sorted;
 if _n_<=&cap.;
 keep cust_id destination offer_id send_key;
run;
proc sql;
 create table work.sms_summary as
 select count(*) as rows_sent,
        count(distinct send_key) as unique_keys,
        sum(missing(destination)) as invalid
 from work.sms_ready;
quit;
data _null_;
 set work.sms_ready;
 file "&outdir./&batch._sms.txt"
  encoding='utf-8'
  dsd dlm='09'x lrecl=32767;
 put cust_id destination offer_id send_key;
run;
proc print data=work.sms_summary noobs;
run;

/* Reconcile this step by region before downstream selection. */
proc sql;
 create table work.audit_09_sms as
 select region,
        count(*) as row_count,
        count(distinct cust_id) as unique_customers,
        sum(missing(metric)) as missing_measure,
        sum(metric) as total_measure,
        min(metric) as low_measure,
        max(metric) as high_measure,
        avg(metric) as avg_measure,
        std(metric) as sd_measure
 from work.sms_queue
 group by region
 order by region;
quit;
proc print data=work.audit_09_sms noobs;
 var region row_count unique_customers
     missing_measure total_measure
     low_measure high_measure avg_measure sd_measure;
 format total_measure avg_measure comma18.2;
 sum row_count missing_measure;
run;
