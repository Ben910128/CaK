/* FUND | fund exposure | B_audience/05_Hygiene.sas | 202611 */
/* 上批名单只作外部输入，不跨批追溯。 */
%suppress(src=wrk.base,dst=wrk.clean);
%let month=&prior.;
proc sql;
 create table work.no_repeat as
 select a.*
 from wrk.clean a
 left join wrk.last_target_&month. p
 on a.cust_id=p.cust_id
 where p.cust_id is null;
quit;
data work.contacts;
 set work.no_repeat;
 length route $1 reject_reason $24;
 if missing(email) then email_ok='N';
 if missing(mobile) then sms_ok='N';
 if holdout then do;
   reject_reason='CONTROL';
   route='N';
 end;
 else if sms_ok='Y' then route='S';
 else if email_ok='Y' then route='E';
 else do;
   reject_reason='NO_CONSENT';
   route='N';
 end;
 label route='Final delivery channel'
       reject_reason='Reason for suppression';
 format route $delivery.;
run;
proc sort data=work.contacts out=work.contact_order;
 by cust_id priority descending metric;
run;
data wrk.target;
 set work.contact_order;
 by cust_id;
 if first.cust_id;
 if route in ('E','S');
 if metric < &floor_amt. then delete;
run;
%audit_flags(wrk.clean);

/* Reconcile this step by route before downstream selection. */
proc sql;
 create table work.audit_05_hygiene as
 select route,
        count(*) as row_count,
        count(distinct cust_id) as unique_customers,
        sum(missing(metric)) as missing_measure,
        sum(metric) as total_measure,
        min(metric) as low_measure,
        max(metric) as high_measure,
        avg(metric) as avg_measure,
        std(metric) as sd_measure
 from work.contacts
 group by route
 order by route;
quit;
proc print data=work.audit_05_hygiene noobs;
 var route row_count unique_customers
     missing_measure total_measure
     low_measure high_measure avg_measure sd_measure;
 format total_measure avg_measure comma18.2;
 sum row_count missing_measure;
run;
