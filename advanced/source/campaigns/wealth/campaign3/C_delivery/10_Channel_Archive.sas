/* FUND | fund exposure | C_delivery/10_Channel_Archive.sas | 202611 */
/* Keep the send ledger as a native SAS data set for the next batch. */
proc sql;
 create table work.sent as
 select cust_id,offer_id,send_key,'E' as channel
 from work.email_ready
 union all
 select cust_id,offer_id,send_key,'S' as channel
 from work.sms_ready;
quit;
proc sort data=work.sent out=work.sent_sorted;
 by cust_id channel;
run;
data wrk.last_target_202611;
 set work.sent_sorted;
 by cust_id;
 length campaign $16;
 campaign="&campaign.";
 sent_date="&asof."d;
 format sent_date yymmdd10.;
 if first.cust_id;
 keep cust_id channel campaign sent_date;
run;
proc sql;
 create table work.delivery_audit as
 select t.cust_id,
        s.channel,
        t.route,
        t.metric,
        t.segment,
        t.region,
        t.priority,
        case when missing(s.cust_id) then 'OVER_CAP'
             when s.channel ne t.route then 'MISMATCH'
             else 'SENT' end as delivery_status
 from wrk.target t
 left join work.sent s
 on t.cust_id=s.cust_id;
quit;
proc freq data=work.delivery_audit;
 tables delivery_status*route / missing;
run;
proc contents data=wrk.last_target_202611 varnum;
run;

/* Reconcile this step by delivery_status before downstream selection. */
proc sql;
 create table work.audit_10_channel_archive as
 select delivery_status,
        count(*) as row_count,
        count(distinct cust_id) as unique_customers,
        sum(missing(metric)) as missing_measure,
        sum(metric) as total_measure,
        min(metric) as low_measure,
        max(metric) as high_measure,
        avg(metric) as avg_measure,
        std(metric) as sd_measure
 from work.delivery_audit
 group by delivery_status
 order by delivery_status;
quit;
proc print data=work.audit_10_channel_archive noobs;
 var delivery_status row_count unique_customers
     missing_measure total_measure
     low_measure high_measure avg_measure sd_measure;
 format total_measure avg_measure comma18.2;
 sum row_count missing_measure;
run;
