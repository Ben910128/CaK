/* FUND | fund exposure | B_audience/06_Precount.sas | 202611 */
/* Precount uses post-suppression rows, split by channel. */
%by_region(src=wrk.target,dst=work.regional);
proc sql;
 create table wrk.precount as
 select region,
        segment,
        route,
        count(*) as recipients,
        count(distinct cust_id) as customers,
        sum(metric) as exposure,
        sum(accounts) as accounts,
        sum(priority=1) as urgent,
        sum(priority=2) as medium,
        sum(priority=3) as standard,
        min(metric) as low_value,
        max(metric) as high_value,
        mean(metric) as mean_value
 from wrk.target
 group by region,segment,route
 order by region,segment,route;
quit;
proc sql noprint;
 select count(*) into :target_count trimmed
 from wrk.target;
quit;
%put NOTE: provisional population &target_count.;
proc tabulate data=wrk.target missing;
 class region segment route;
 var metric;
 table region all,
       route*(segment all)*(n metric*sum);
run;
proc freq data=wrk.target;
 tables route*priority
        region*route
        risk_level*priority / missing;
run;
proc report data=wrk.precount nowd;
 column region segment route recipients exposure;
 define region / group;
 define segment / group;
 define route / group;
 define recipients / analysis sum;
 define exposure / analysis sum format=comma18.2;
 rbreak after / summarize;
run;
%report_counts(ds=wrk.target);

/* Reconcile this step by segment before downstream selection. */
proc sql;
 create table work.audit_06_precount as
 select segment,
        count(*) as row_count,
        count(distinct cust_id) as unique_customers,
        sum(missing(metric)) as missing_measure,
        sum(metric) as total_measure,
        min(metric) as low_measure,
        max(metric) as high_measure,
        avg(metric) as avg_measure,
        std(metric) as sd_measure
 from wrk.target
 group by segment
 order by segment;
quit;
proc print data=work.audit_06_precount noobs;
 var segment row_count unique_customers
     missing_measure total_measure
     low_measure high_measure avg_measure sd_measure;
 format total_measure avg_measure comma18.2;
 sum row_count missing_measure;
run;
