/* FUND | fund exposure | A_sources/03_Signal.sas | 202611 */
/* Portfolio allocation and a reusable scoring function. */
proc fcmp outlib=work.funcs.scoring;
 function haircut(value,risk);
  if missing(value) then return(.);
  rate=min(0.8,max(0,risk*0.08));
  return(value*(1-rate));
 endsub;
run;
options cmplib=work.funcs;
proc sql;
 create view work.exposure as
 select cust_id,market_value,product_id
 from ods.fund_position
 where valuation_dt="&asof."d;
quit;
proc summary data=work.exposure nway;
 class cust_id;
 var market_value;
 output out=work.nav_summary(drop=_type_ _freq_)
  sum=total_nav
  max=largest_nav
  n=lots;
run;
proc sql;
 create table work.signal as
 select n.cust_id,
        n.total_nav,
        n.lots,
        c.risk_level,
        case when n.total_nav>0
             then n.largest_nav/n.total_nav
             else . end as concentration,
        haircut(n.total_nav,c.risk_level) as score
 from work.nav_summary n
 inner join work.eligible_customer c
 on n.cust_id=c.cust_id;
quit;
proc rank data=work.signal out=work.buckets
 groups=10 descending;
 var score;
 ranks decile;
run;
%pull_remote(enabled=N);

/* Reconcile this step by decile before downstream selection. */
proc sql;
 create table work.audit_03_signal as
 select decile,
        count(*) as row_count,
        count(distinct cust_id) as unique_customers,
        sum(missing(score)) as missing_measure,
        sum(score) as total_measure,
        min(score) as low_measure,
        max(score) as high_measure,
        avg(score) as avg_measure,
        std(score) as sd_measure
 from work.buckets
 group by decile
 order by decile;
quit;
proc print data=work.audit_03_signal noobs;
 var decile row_count unique_customers
     missing_measure total_measure
     low_measure high_measure avg_measure sd_measure;
 format total_measure avg_measure comma18.2;
 sum row_count missing_measure;
run;
